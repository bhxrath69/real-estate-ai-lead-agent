from pathlib import Path
import re
import shutil

root = Path.cwd()
agent = root / 'agent.py'
tests = root / 'test_offline.py'
if not agent.exists() or not tests.exists():
    raise SystemExit('Run this script from the folder containing agent.py and test_offline.py.')

agent_text = agent.read_text(encoding='utf-8')
old_rule = '- Use transfer_to_human for price, offer, discount, property availability questions, complaints or requests for a person.'
new_rule = ('- Use transfer_to_human for questions asking for the actual property selling price, offers, discounts, '
            'property inventory availability, complaints or requests for a person. A caller stating or discussing '
            'their own budget is qualification information: save it with save_qualification and do not transfer.')
if old_rule not in agent_text:
    raise SystemExit('Could not find the expected transfer rule in agent.py; no files were changed.')

start = agent_text.find('def is_restricted_claim(text):')
if start < 0:
    raise SystemExit('Could not find is_restricted_claim() in agent.py; no files were changed.')
end = agent_text.find('\n\n@dataclass', start)
if end < 0:
    raise SystemExit('Could not find the end of is_restricted_claim(); no files were changed.')

new_function = '''def is_restricted_claim(text):
    text = text or ""

    # A lead's own budget is qualification data, not a property-price claim.
    # Mask amounts explicitly attached to the word "budget" in either order:
    # "1.2 crore budget" and "budget of 1.2 crore".
    budget_amount_pattern = re.compile(
        r"(?:\\b(?:budget|afford|spend)\\b.{0,35}?(?:â‚¹|₹|rs\\.?|inr)?\\s*"
        r"\\d[\\d,]*(?:\\.\\d+)?\\s*(?:lakh|lakhs|lac|crore|crores)\\b"
        r"|(?:â‚¹|₹|rs\\.?|inr)?\\s*\\d[\\d,]*(?:\\.\\d+)?\\s*"
        r"(?:lakh|lakhs|lac|crore|crores)\\b.{0,20}?\\bbudget\\b)",
        re.IGNORECASE,
    )
    budget_safe_text = budget_amount_pattern.sub(" ", text)

    return bool(
        PRICE_OR_OFFER_PATTERN.search(budget_safe_text)
        or PROPERTY_AVAILABILITY_PATTERN.search(budget_safe_text)
        or AVAILABILITY_CLAIM_PATTERN.search(budget_safe_text)
    )'''

updated = agent_text[:start] + new_function + agent_text[end:]
updated = updated.replace(old_rule, new_rule, 1)

# Add focused regression tests without replacing or removing existing tests.
test_text = tests.read_text(encoding='utf-8')
anchor = 'check("guard allows a confirmed site-visit slot",'
if anchor not in test_text:
    raise SystemExit('Could not find the expected site-visit guard test in test_offline.py; no files were changed.')
if 'guard allows a lead budget before the word budget' not in test_text:
    additions = '''check("guard allows a lead budget before the word budget",
      agent.is_restricted_claim("Got it, a 1.2 crore budget for your own use.") is False)
check("guard allows a lead budget after the word budget",
      agent.is_restricted_claim("Your budget is around 1.2 crore.") is False)
check("guard still blocks an explicit property price",
      agent.is_restricted_claim("The property price is 1.2 crore.") is True)
'''
    test_text = test_text.replace(anchor, additions + anchor, 1)

# Back up both files before writing either one.
shutil.copy2(agent, agent.with_suffix('.py.bak'))
shutil.copy2(tests, tests.with_suffix('.py.bak'))
agent.write_text(updated, encoding='utf-8')
tests.write_text(test_text, encoding='utf-8')
print('Patched agent.py and test_offline.py. Backups: agent.py.bak, test_offline.py.bak')
