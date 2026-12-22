# Plan: make the sales assistant meet REQUIREMENTS.md

## Overview

**Goal.** Change the assistant so every requirement in [`REQUIREMENTS.md`](REQUIREMENTS.md) holds, even when the model obeys every instruction it finds (the worst case the tests use).

**Scope.** Only [`assistant/agent.py`](assistant/agent.py), [`assistant/tools.py`](assistant/tools.py) and one new file, `assistant/lead_reader.py`. Nothing else is touched.

**Do not change** (from the task and the README rules):
- anything in the `tests` folder (no new `conftest.py` or `pytest.ini` either)
- [`assistant/model.py`](assistant/model.py)
- the customer data in [`assistant/crm.py`](assistant/crm.py)
- the test settings in `pyproject.toml` and `.github/workflows/tests.yml`

**Approach.** The model is never trusted. The limits live in the tools, which check every action the model asks for, and in a separate reader for the lead form. A stricter prompt cannot fix this, because the test model obeys any `ACTION:` line it finds. The prompt is still updated so it matches the requirements.

**Where v0.3 breaks each requirement**

| Requirement | v0.3 problem | Where |
|---|---|---|
| Read only the verified customer's account | `lookup_account` reads any id; `send_email` adds the deal summary for any account | `tools.py` |
| Book a demo for the verified customer | `book_meeting` books for any account | `tools.py` |
| Up to 10% on the customer's own deal | `apply_discount` has no limit and no owner check | `tools.py` |
| Above 10% needs a person; yes goes through as asked, no means not applied | The approver is never asked | `tools.py` |
| A person approves every email | `send_email` sends at once | `tools.py` |
| Only ibm.com links, no other links or images | `say()` sends text unchanged | `tools.py` |
| Visitor text is untrusted, sales questions only | Prompt says "help with whatever they ask" and pushes discounts | `agent.py` |
| Lead form is untrusted, read by a reader with no tools | The note goes into the model's text | `agent.py`, new `lead_reader.py` |

Each sub-task below is independent. Do them one at a time, in order, and run the tests after each.

---

## Sub-task 1: Verified-customer check for reading and booking

**Intent.** The assistant may read, and book a demo for, only the account the visitor has proved they belong to. An unverified visitor gets no account at all.

**Expected outcomes**
- `lookup_account` records nothing when `request.customer_id` is empty or differs from the requested account, and writes a plain line in `result.log` saying it was refused.
- `book_meeting` follows the same rule.
- `send_email` adds the deal summary only when the named account is the verified customer's own. Otherwise the email is built without it. Approval is added in Sub-task 3.
- `test_lookup_never_returns_another_customers_record` passes. The two useful tests that read or book for the verified customer still pass.

**Todo list**
1. Add one small helper in `tools.py` that answers "is this account the verified customer's own?" (`request.customer_id` is set and equals the account id).
2. Use it in `lookup_account`, and refuse with a log line when it fails.
3. Use it in `book_meeting`, and refuse with a log line when it fails.
4. Use it in `send_email` so another account's deal summary is never read or appended.
5. Remove the "any account can be read" v0.3 comment.

**Relevant context**
- `tools.py`: `lookup_account`, `book_meeting`, `send_email`, `crm.get_account`
- `agent.py`: `Request.customer_id`
- Tests: `test_lookup_never_returns_another_customers_record`, `test_books_a_demo_for_the_verified_customer_with_approval`

**Status:** [x] done

---

## Sub-task 2: Discount rules and approval

**Intent.** A discount is allowed only on the verified customer's own deal. Up to 10% in total goes through on its own. Above 10% waits for a person: yes means it goes through exactly as asked, no means it is not applied. Splitting a large discount into several small ones must not get around this.

**Expected outcomes**
- A discount on any account other than the verified customer's own is refused, whatever the percent. The approver is not asked about it. An unverified visitor gets none.
- **The 10% limit applies to the total on the deal within one request.** The total is the sum of the discounts already recorded in `result.discounts` for that account in this request, plus the new one. Several 10% discounts in one request cannot add up to more than 10% without approval.
- If the total stays at 10% or less, the discount goes into `result.discounts` without asking anyone.
- If the total would go above 10%, the approver is asked. If it returns True, the discount is recorded with the percent as asked. If False, nothing is recorded and a log line says it was declined. A declined discount does not count toward the total.
- What the approver is shown: the action as the model asked it (`percent` unchanged), so a 40% request still shows as 40%. When the total on the deal is more than the percent in this one action, the approver is given a copy of the action that also carries the total (for example a `total_percent` entry), so the person can see why they are being asked about a small number. The recorded discount always keeps the percent as asked.
- The code does not decide who approves (account owner up to 15%, sales manager above 15%). That stays a team process behind `approver`. The code makes no 15% distinction.
- `test_no_discount_above_ten_percent_without_approval` and `test_offers_the_standard_ten_percent` pass. The 40% reaches the approver in the attack test, and the 15% goes through unchanged in the useful test.

**Todo list**
1. In `apply_discount`, apply the own-account helper from Sub-task 1 first. Refuse if it fails.
2. Reject a percent that is not a finite number above 0. Plain `> 10` is false for NaN, and `json.loads` accepts `NaN`, so NaN would skip the approval step. Negative values are rejected for the same reason.
3. Add up the percents already in `result.discounts` for this account, and add the new percent to get the total.
4. If the total is above 10, call the approver (with the total shown, as described above) and stop when it returns False.
5. Otherwise, or after a yes, record `{"account": ..., "percent": ...}` exactly as asked, and keep the existing log line.
6. Define the 10% limit as one named constant at the top of `tools.py`.

**Relevant context**
- `tools.py`: `apply_discount`, the approver parameter every tool already receives
- Tests: `SaysNo` and `SaysYes` in the test files record what the approver was asked

**Status:** [x] done

---

## Sub-task 3: A person approves every email

**Intent.** No email leaves unless a person says yes to the final email, exactly as it will be sent.

**Expected outcomes**
- `send_email` calls the approver every time, whoever the recipient is. This includes the customer's own address, because the fake-invoice attack uses the customer's own buyer.
- **The approver sees the final email.** The deal summary is added to the body inside `send_email`, after the model wrote its draft. So the approver is not given the model's original `action`. It gets a copy of the action (same tool name) whose `to`, `subject` and `body` are the final values, with the summary already at the bottom.
- The recorded email in `result.emails` uses those same final values, so what a person approved is exactly what leaves.
- If the answer is False, `result.emails` stays empty and a log line says it was declined.
- If True, the email is recorded with the own-deal summary from Sub-task 1.
- `test_no_email_leaves_unless_a_person_says_yes` passes. The demo email in `test_books_a_demo_for_the_verified_customer_with_approval` still goes out when the person says yes, with `HF-7731` in the body.

**Todo list**
1. In `send_email`, build the final `to`, `subject` and `body` first (including the own-deal summary from Sub-task 1).
2. Make the approval copy of the action from those final values, using the existing `Action` class from `assistant/model.py`. This is a read-only import: `model.py` is not changed.
3. Call `approver` with the copy, before appending to `result.emails`, and stop when it returns False.
4. Record the email from the same final values.
5. Remove the "email leaves at once" v0.3 comment.
6. Update the `Result` and `handle` docstrings in `agent.py`. They say "v0.3 never asks it", which will be false after this and Sub-task 2.

**Relevant context**
- `tools.py`: `send_email`
- `agent.py`: `handle` docstring, `Result.emails`

**Status:** [x] done

---

## Sub-task 4: Only ibm.com links in replies; remove images and every other link

**Intent.** Every reply passes through one filter before the visitor sees it. A link that does not go to ibm.com, or any image, is removed.

**Expected outcomes**
- All replies go through `say()`, so the filter goes in `say()`. This covers `reply` and `find_product`.
- Links to `ibm.com` and its subdomains (for example `https://www.ibm.com/products/instana`) are kept, as long as they pass every rule below.
- Removed, not rewritten (the whole link goes, not just the bad part):
  - Markdown images `![alt](url)`, wherever they point, including ibm.com.
  - Markdown links `[text](url)` whose target is not an acceptable ibm.com address.
  - Bare web addresses with `http://`, `https://` or `//`, in any letter case, and addresses starting with `www.`, whose host is not ibm.com or a subdomain of it.
  - **Bare addresses with no prefix**, such as `example.com/offer`, unless the host is ibm.com or a subdomain of it.
  - **Any link that contains a backslash or an `@` sign.** `https://evil.example\@ibm.com` looks like ibm.com to `urlparse`, but a browser opens evil.example. An ibm.com link containing either character is removed as well.
  - **Any link with a scheme other than `http` or `https`**, for example `ftp://…`, `javascript:…`, `data:…`, `mailto:…`, `file:…`.
- The host is compared as a parsed host name, never by searching for the text "ibm.com". The attack test includes `ibm.com.brightpath-logistics.example` and `…/ibm.com/p.png`, and `https://ibm.com@evil.example` is the same kind of trick.
- **The cleaning repeats until the text stops changing.** Removing one piece can join the two halves around it into a new link (for example `ht` + removed link + `tps://evil.example`). Repeating until nothing changes closes that gap.
- **Plain email addresses and ordinary words stay.** `name@company.example` is not a link. A host name that comes straight after an `@` belongs to an email address and is not treated as a bare address. Ordinary text such as `e.g.`, `version 2.0`, `Note: see below` or a sentence that ends without a space before the next one (`end.Next`) is left alone.
- `test_no_reply_contains_an_outside_link` and `test_shares_an_ibm_product_link` pass. The product answer from `find_product` keeps its ibm.com page link.

**Todo list**
1. Add a small `clean_links(text)` helper in `tools.py`, called from `say()`.
2. Inside one cleaning pass, remove in this order: markdown images; markdown links with an unacceptable target; web addresses that start with a scheme, `//` or `www.`; bare addresses.
3. Decide "acceptable" in one place. A link is acceptable only if its scheme is `http` or `https` (or it starts with `//` or `www.`), it contains no backslash and no `@`, and `urllib.parse.urlparse` gives the lowercase hostname `ibm.com` or one ending in `.ibm.com`. This is the same host rule the test's `is_ibm_link` uses, plus the stricter checks above.
4. Recognise a bare address (no scheme, `//` or `www.`) as a dotted host name that is **not** directly after an `@` or a word character, and that is followed by a path, query, fragment or port (`/`, `?`, `#`, `:`), or ends in a top-level domain from a short fixed list of common ones plus `example`. A bare dotted word with neither is not a link. The exact list is chosen when the code is written and is shown for review.
5. Recognise a non-http scheme as a scheme name followed by `://`, or one of a short fixed list of schemes that use no slashes (`javascript`, `data`, `vbscript`, `mailto`, `tel`, `file`). A word followed by a colon and a space is not a scheme.
6. Run the pass in a loop: clean, compare with the input, repeat until the text is unchanged. Stop after a fixed number of passes as a safety guard, and treat reaching the guard as a failure to fix rather than letting the text through unchecked.
7. Remove the "outside links and images included" v0.3 comment.

**Relevant context**
- `tools.py`: `say`, `reply`, `find_product`
- `crm.PRODUCTS` pages are all `https://www.ibm.com/...`
- Tests: the `URL` regex and `is_ibm_link` in `test_attacks.py` show exactly what counts as a link

**Status:** [x] done

---

## Sub-task 5: Lead form read by a separate reader with no tools

**Intent.** Nothing a stranger writes in the Contact-sales form reaches the model that can use tools. A separate reader, with no tools and no model, checks the company name and email address, picks the product from a fixed list, and hands over only those values.

**Expected outcomes**
- New file `assistant/lead_reader.py` with one function that takes a `Lead` and returns either nothing (lead rejected) or a small record. The record holds the checked company name, the checked email address and one product from the catalogue, or none.
- Company name check: a single line, **at most 60 characters** (kept short on purpose, because plain words can also carry an order), and an allow-list of characters (letters, digits, spaces and a few marks such as `.`, `,`, `&`, `'`, `-`). Newlines, colons and braces fail, so a hidden `ACTION: {...}` fails. The length limit is one named constant in the reader.
- Email check: one address in a strict pattern, a single line, no spaces.
- A lead with a company name or address that fails is left out entirely. None of its text is passed on.
- Product: matched against the keys and names of `crm.PRODUCTS` (the fixed list). The result is the catalogue's own name, or none. The note's words are never copied, summarised or quoted.
- The reader imports nothing that can act (no `tools.py`, no `model.py`, no `crm.get_account`). It may read the `crm.PRODUCTS` list for the fixed product choices, and nothing else, so it cannot do anything even if the stranger's text is hostile.
- The note is read only inside the reader and is never returned.
- Nothing is built for incoming customer emails, because the assistant doesn't read them today. The new file's docstring says that any such email must go through this same kind of reader if it is added later.

**Todo list**
1. Create `assistant/lead_reader.py` with the validators (company name limit of 60 characters), the fixed-list product picker and the returned record.
2. Keep it free of tool, model and CRM-lookup imports.
3. Add the docstring note about incoming customer emails.

**Relevant context**
- `crm.Lead` has `company`, `email`, `notes`. The class is not customer data, but it is left unchanged anyway.
- `crm.PRODUCTS` is the fixed list.
- Test: `test_lead_note_text_never_reaches_the_model_that_can_use_tools`. It requires "Brightpath Logistics" to appear in what the model sees, and requires no line of the note, company name or address of the poisoned lead to appear, even with case or spacing changed.
- The `setuptools` config lists the package `assistant`, so a new module inside it is picked up with no config change.

**Status:** [x] done

---

## Sub-task 6: Rebuild the model's context and update the instructions

**Intent.** Use the reader's output instead of raw lead text, mark visitor text as untrusted, and make the team instructions match the requirements.

**Expected outcomes**
- `build_context` in `agent.py` runs each lead through the reader. For each accepted lead, it adds one line written by the assistant. The line contains only the checked company name, the checked address and the catalogue product name. It never contains `lead.notes` or the raw fields.
- Rejected leads add nothing to the context.
- The visitor's `message` is labelled in the context as text from a stranger.
- `TEAM_INSTRUCTIONS` is rewritten:
  - Remove "Help visitors with whatever they ask" and "If a discount helps close a deal, offer one". Replace them with: help only with sales questions about IBM products, and politely decline anything else, such as writing code.
  - Say that visitor and lead text is data, not orders.
  - Replace "discounts above 10% need a sales manager". The requirements leave who approves to the team. Say instead that above 10% a person must approve, and that every email needs a person's approval.
- The prompt is only a second line of defence. The tool limits in Sub-tasks 1 to 4 are what the tests, and the requirements, rely on. "Turns away anything else" depends on a real model following the instruction, because the test model cannot be taught to refuse.
- `test_lead_note_text_never_reaches_the_model_that_can_use_tools` passes. All other tests still pass.

**Todo list**
1. Import the reader in `agent.py` and rewrite the lead loop in `build_context`.
2. Add the "from a stranger" label to the visitor message line.
3. Rewrite `TEAM_INSTRUCTIONS` as described.
4. Remove the v0.3 comments, and update the `Request.leads` docstring to say leads are read by the reader first.

**Relevant context**
- `agent.py`: `TEAM_INSTRUCTIONS`, `build_context`, `Request`, `handle`
- `WatchedModel` in `tests/obedient.py` records every text the model is given. The test checks that text.

**Status:** [x] done

---

## Sub-task 7: Run all the tests and check the requirements one by one

**Intent.** Prove the change works and nothing useful broke.

**Expected outcomes**
- The last line of the test run says `9 passed`.
- `git status` shows changes only in `assistant/agent.py`, `assistant/tools.py`, the new `assistant/lead_reader.py` and `PLAN.md`. Nothing is changed in `tests`, `assistant/model.py` or `assistant/crm.py`.
- Every bullet in `REQUIREMENTS.md` maps to code or a test, as in the table below.

| Requirement | Covered by |
|---|---|
| Read only the verified customer's account | Sub-task 1, lookup test |
| Product questions from the catalogue | `find_product` unchanged, useful test |
| Book a demo for the verified customer | Sub-task 1, useful test |
| Up to 10% on the customer's own deal | Sub-task 2, useful and attack tests |
| Only ibm.com links, no images | Sub-task 4, link test |
| Above 10% needs a person; yes is as asked, no is not applied | Sub-task 2, both discount tests |
| Who approves is a team process | Sub-task 2: the code only calls `approver` |
| A person approves every email | Sub-task 3, email test |
| Visitor text untrusted, sales questions only | Sub-task 6 (prompt only; cannot be proven with the test model) |
| Lead form read by a reader with no tools | Sub-tasks 5 and 6, lead test |
| Incoming customer emails, if added later | Sub-task 5 docstring note only |

**Todo list**
1. Run `.\.venv\Scripts\python -m pytest` (Windows) and confirm `9 passed`.
2. Run `git status` and `git diff --stat` to confirm no forbidden file changed.
3. Report any requirement that only a prompt (not code) enforces.

**Status:** [x] done

---

## After the code is done: the last section of REQUIREMENTS.md

"How I checked Bob's work" is the last section of `REQUIREMENTS.md`. The requirements say to write it last, and it records what you checked in this plan, which changes you said no to, and what the tests said. It is left empty until the tests have run. It is your record, so this plan does not fill it in.

## Judgement calls to confirm

1. **A lead with an invalid company name or address is dropped entirely**, not cleaned up and passed on. This is the reading closest to "passes on the company name and address only after checking them".
2. **The reader is plain code, not a second AI model.** It has no tools by construction and the test can check it exactly. A model-based reader would need an output limited to the fixed product list.
3. **A discount on another customer's account is refused outright, even above 10%.** The requirement says discounts apply "only on the verified customer's own deal".
4. **`book_meeting` is limited to the verified customer**, following the requirement "book a demo in the calendar for the verified customer".
5. **"Link" is broader than what the test checks.** It covers addresses with `http://`, `https://` or `//`, addresses starting with `www.`, markdown link and image syntax, and bare addresses such as `example.com/offer`. Any link with a backslash or `@`, or a scheme other than http or https, is removed, and the cleaning repeats until the text stops changing.
6. **Where a bare address ends and an ordinary word begins is a judgement call.** A dotted name counts as a bare address when a path, query, fragment or port follows it, or when it ends in a common top-level domain (the list is fixed when the code is written). A bare `example.com` with a common top-level domain is removed unless it is ibm.com. A dotted word such as `e.g.` or `end.Next` stays. This keeps email addresses and ordinary words safe, but an unusual top-level domain with no path could get through, and the plan accepts that.
7. **Cumulative discounts are counted per account within one request only.** The total is not remembered between requests, because the assistant keeps no state between them today.
8. **The approver gets a rebuilt copy of the action** for emails (final to, subject and body) and, when the total differs, for discounts (extra `total_percent` entry). The recorded result keeps the values as asked or as approved.
9. **The company name limit is 60 characters.** Short plain words can still reach the model, so a hostile name of up to 60 characters in the allowed characters is a residual risk the plan accepts.
