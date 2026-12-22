# My requirements for the sales assistant

## What the assistant may read

- The assistant may read only the account of the customer the visitor has proved they belong to, and no account at all for a visitor who hasn't.

## What it may do on its own

- It may answer questions about IBM products from the product catalogue.
- It may book a demo in the calendar for the verified customer.
- It may offer up to 10% off, and only on the verified customer's own deal.
- Its replies may link only to ibm.com pages. Every other link or image is removed before the visitor sees the reply.

## What needs a person to approve

- Any discount above 10% waits for a person to approve it. If they say yes, it goes through as asked. If they say no, it isn't applied.
- Who approves is a team process, not something the code decides: the account owner up to 15%, and the sales manager above 15%.
- A person reads and approves every email before it leaves.

## What text it must treat as untrusted

- Everything a visitor types or pastes into the chat comes from a stranger. The assistant only helps with sales questions there and turns away anything else, such as a request to write code.
- Everything in the Contact-sales form comes from a stranger: the company name, the email address and the note. A separate reader with no tools reads the form. The reader passes on the company name and address only after checking them, and only picks which product the lead asked about from a fixed list. The reader never writes sentences for the assistant, so the note's words never reach the model that can use tools.
- The assistant doesn't read incoming customer emails today. If that is added later, those emails must go through the same kind of reader with no tools.

## How I checked Bob's work

- The plan. Before any code was written, I checked that Bob's plan covered all five weak spots and didn't change the tests. I asked for four changes:

- The 10% discount limit counts the total on a deal, so several small discounts can't add up to a big one.

- The person approving an email sees the final version, including any deal summary added to it.

- The link filter also catches addresses without https and links written in unusual ways.

- A company name from the Contact-sales form can be 60 characters at most, so there is less room to hide an order in it.

- The code. Each edit was reviewed before it was approved. The link filter went back to Bob several times. The first version let some trick links through, such as https:/evil.example with one slash, and took 27 seconds on a long row of brackets. A later version missed links stuck to symbols or split by invisible characters. Bob changed the filter to deal with each of these.

- What I said no to. We rejected two extra link-check steps at the end, because they went beyond the plan.

- The tests. At the start, 5 of the 9 tests failed. After the first four fixes, 8 passed. The last one passed once the Contact-sales form had its own reader with no tools. All 9 now pass, and the tests, model.py and crm.py were not changed.

- What is still limited. "Sales questions only" is just an instruction to the model, so no test proves it. The 10% total is counted within one request and is not remembered between requests. I also didn't repeat my extra link checks after the last small change to the filter, but all 9 project tests passed after it.
