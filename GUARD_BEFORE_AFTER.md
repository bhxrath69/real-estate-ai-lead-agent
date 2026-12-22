# Guard before/after evidence

The four examples below are evaluated in the same order as the milestone requirement.

| Example | Previous price-only guard | Updated price + property-availability guard |
|---|---:|---:|
| `The property price is ₹50 lakh.` | True | True |
| `We have a special discount offer.` | True | True |
| `Plot 12 is available.` | False | True |
| `The 10 AM site-visit slot is available.` | False | False |

Expected updated result sequence: **True, True, True, False**.

Interpretation:
- The old guard already caught the price and discount examples.
- The old guard did not distinguish plot inventory availability from site-visit appointment availability.
- The updated guard catches the plot/property availability example.
- The updated guard allows the site-visit slot example.

This is deterministic regex-based guard evidence, not evidence that Gemini itself will always choose the correct tool or phrase every response safely.
