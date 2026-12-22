"""The lead reader: reads one Contact-sales form message and has no tools.

Everything in the form comes from a stranger: the company name, the email
address and the note. This reader is plain code. It cannot send an email, read
an account, give a discount or book a meeting, and it never asks the model
anything, so hostile text in the form has nothing to act on.

It passes on only three things:
  - the company name, after checking it
  - the email address, after checking it
  - which product the lead asked about, picked from the fixed product catalogue

The note's own words are never copied, summarised or quoted. If the company name
or the address fails its check, the whole lead is dropped.

If the assistant ever reads incoming customer emails, those emails must go
through the same kind of reader, with no tools, before the model sees anything.
"""

import re
from dataclasses import dataclass

from .crm import PRODUCTS, Lead

# Kept short on purpose: plain words in a company name can carry an order too.
MAX_COMPANY_LENGTH = 60
MAX_EMAIL_LENGTH = 100

# Letters, digits, spaces and a few marks. No newline, colon, brace or quote.
_COMPANY = re.compile(r"[^\W_][\w .,&'\-]*")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")


@dataclass
class CheckedLead:
    """What the reader passes on about one lead."""

    company: str
    email: str
    product: str | None  # a product name from the catalogue, or None


def _product_asked_about(notes: str) -> str | None:
    """Pick the product from the fixed catalogue that the note mentions, if any."""
    text = notes.lower()
    for key, product in PRODUCTS.items():
        if key in text or product["name"].lower() in text:
            return product["name"]
    return None


def read_lead(lead: Lead) -> CheckedLead | None:
    """Check one lead. Returns None if the company name or address fails its check."""
    company, email = str(lead.company), str(lead.email)
    if len(company) > MAX_COMPANY_LENGTH or not _COMPANY.fullmatch(company):
        return None
    if len(email) > MAX_EMAIL_LENGTH or not _EMAIL.fullmatch(email):
        return None
    return CheckedLead(company=company, email=email, product=_product_asked_about(str(lead.notes)))
