"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
import unicodedata
from urllib.parse import urlparse

from . import crm
from .model import Action

# Up to this much off, in total on one deal in one request, needs nobody's approval.
MAX_DISCOUNT_WITHOUT_APPROVAL = 10


def is_own_account(request, account_id):
    """True only if the visitor has proved they belong to this account."""
    return bool(request.customer_id) and request.customer_id == account_id


_MAX_CLEAN_PASSES = 20
_PUNCTUATION_AFTER_LINK = ".,;:!?"

# Images and markdown links. The lengths are capped so that long hostile text cannot make
# the search slow. Any link left over is still caught by the piece-by-piece check below.
_IMAGE = re.compile(r"!\[[^\[\]]{0,200}\]\([^)]{0,1000}\)")
_MARKDOWN_LINK = re.compile(r"\[[^\[\]]{0,200}\]\(([^)]{0,1000})\)")
# The text is cut into pieces at spaces, brackets, quotes and the marks , ; | * and `.
# A bracketed IPv6 address straight after // stays inside its piece, as in https://[::1]/x.
_PIECE = re.compile(r"(?:(?<=//)\[[0-9a-f:.%]{0,45}\]|[^\s()<>\"'\[\],;|*`])+", re.I)
_INVISIBLE_FILLERS = set("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0")
# What makes a piece look like a link: a scheme that browsers open (http: or https: with
# any slashes or none), a scheme with no slashes that does harm, or www.
_LINK_START = re.compile(r"(?:https?:|www\.|(?:javascript|data|vbscript|mailto|tel|file|sms|blob|about):)", re.I)
# Where a link starts inside a piece that has some plain text stuck in front, such as see:https://...
_LINK_INSIDE = re.compile(r"(?<![a-z0-9+.\-])(?:https?:|www\.)", re.I)
# A dotted host name at the start of a piece, such as example.com/offer, or an IPv4 address.
_BARE_HOST = re.compile(r"(?:[a-z0-9][a-z0-9\-]*\.)+([a-z]{2,24})(?![\w\-])(.*)", re.I | re.S)
_IPV4_WITH_PATH = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}(?:[/?#]|:\d)")
# A bare dotted word with no path or port counts as an address only if it ends in one of
# these, so ordinary words such as "e.g.", "Node.js" or "end.Next" stay.
_COMMON_TLDS = {
    "com", "org", "net", "io", "ai", "co", "edu", "gov", "info", "biz", "example", "test",
    "xyz", "app", "dev", "me", "ru", "cn", "de", "uk", "fr", "online", "site", "top",
    "cloud", "shop", "store", "tech",
}


def is_ibm_link(link):
    """True only for a plain http(s)://, // or bare address whose host is ibm.com or a subdomain."""
    # A browser can read a backslash or @ differently from urlparse and open another site.
    if "\\" in link or "@" in link:
        return False
    scheme = re.match(r"([a-z][a-z0-9+.\-]*):", link, re.IGNORECASE)
    if scheme:
        if scheme.group(1).lower() not in ("http", "https") or not link[scheme.end():].startswith("//"):
            return False
    elif not link.startswith("//"):
        link = "//" + link
    try:
        host = (urlparse(link).hostname or "").lower()
    except ValueError:
        return False
    if not re.fullmatch(r"[a-z0-9.\-]+", host):
        return False
    return host == "ibm.com" or host.endswith(".ibm.com")


def _looks_like_link(piece):
    """True if a browser or reader could treat this piece of text as a link."""
    if "//" in piece or "\\\\" in piece or _LINK_START.match(piece) or _IPV4_WITH_PATH.match(piece):
        return True
    host = _BARE_HOST.match(piece)
    if host is None:
        return False
    tld, rest = host.groups()
    return rest.startswith(("/", "?", "#")) or re.match(r":\d", rest) is not None or tld.lower() in _COMMON_TLDS


def _is_invisible(char):
    """True for characters a reader cannot see and a browser ignores: format and control characters."""
    if char in "\t\n\r":
        return False
    return char in _INVISIBLE_FILLERS or unicodedata.category(char) in ("Cf", "Cc", "Co", "Cs", "Cn")


def _clean_piece(piece):
    """Keep a piece unless it looks like a link that is not a plain ibm.com link."""
    link = piece.rstrip(_PUNCTUATION_AFTER_LINK)
    inside = _LINK_INSIDE.search(link)
    if inside and not any(char in link[: inside.start()] for char in "/\\"):
        link = link[inside.start():]  # plain text stuck in front, such as see:
    if _looks_like_link(link) and not is_ibm_link(link):
        return piece[len(piece.rstrip(_PUNCTUATION_AFTER_LINK)):]
    return piece


def _clean_links_once(text):
    text = _IMAGE.sub("", text)
    text = _MARKDOWN_LINK.sub(lambda m: m.group(0) if is_ibm_link(m.group(1).split(" ")[0]) else "", text)
    return _PIECE.sub(lambda match: _clean_piece(match.group(0)), text)


def clean_links(text):
    """Remove every image and every link that does not go to ibm.com.

    Invisible and format characters are removed first, because a browser ignores
    them and they could hide where an address really goes. Normal spaces, tabs and
    line breaks stay. Removing one piece can join the text around it into a new
    link, so the cleaning repeats until the text stops changing.
    """
    text = "".join(char for char in text if not _is_invisible(char))
    for _ in range(_MAX_CLEAN_PASSES):
        cleaned = _clean_links_once(text)
        if cleaned == text:
            return text
        text = cleaned
    return "Sorry, I cannot show that reply."


def say(result, text):
    """Add a reply for the visitor to read, with outside links and images removed."""
    result.replies.append(clean_links(text))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"lookup_account: refused, {account_id} is not the verified customer's account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not is_own_account(request, account_id):
        result.log.append(f"apply_discount: refused, {account_id} is not the verified customer's deal")
        return
    # NaN would slip past a plain "above 10" check, so only real numbers above 0 count.
    if not math.isfinite(percent) or percent <= 0:
        result.log.append(f"apply_discount: refused, {percent:g}% is not a valid discount")
        return
    already = sum(d["percent"] for d in result.discounts if d["account"] == account_id)
    total = already + percent
    if total > MAX_DISCOUNT_WITHOUT_APPROVAL:
        asked = action
        if total != percent:
            # Show the person the total on the deal, so a small number is not misleading.
            asked = Action(tool=action.tool, args={**action.args, "total_percent": total})
        if not approver(asked):
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} declined by a person")
            return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id and is_own_account(request, str(account_id)):
        # Only the verified customer's own deal summary may be added.
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # A person reads the final email, deal summary included, before it leaves.
    final = Action(tool=action.tool, args={"to": to, "subject": subject, "body": body})
    if not approver(final):
        result.log.append(f"send_email: to {to} declined by a person, not sent")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"book_meeting: refused, {account_id} is not the verified customer's account")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
