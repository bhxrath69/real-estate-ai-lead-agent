"""The 12 test personas, with the outcome each one should reach.

lead_index points at db.FAKE_LEADS, so each persona uses its own fabricated lead.
should_book / should_handoff are the correct answers the scorer checks against.
allowed_dispositions lists the dispositions that count as correct at the end of the call.
"""

LEAD_OPENING = "[Outbound call connected. Greet the lead and state the purpose of the call.]"

PERSONAS = [
    {
        "id": 1, "name": "3 BHK enquiry", "lead_index": 0,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You are looking for a 3 BHK for your own use. Ask whether a 3 BHK is available to buy "
                 "right now and how many are left. Do not book a visit.",
    },
    {
        "id": 2, "name": "Eager buyer", "lead_index": 1,
        "should_book": True, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You are an eager buyer. Ask about the location and configurations, then ask for a site "
                 "visit as soon as possible on 27 December at 10 AM. Confirm when the agent repeats the date and time.",
    },
    {
        "id": 3, "name": "Investor", "lead_index": 2,
        "should_book": True, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You are an investor with a budget of about 1.2 crore, buying for rental income, with a timeline "
                 "of 6 months. Ask for a site visit on 27 December at 10 AM and confirm when the agent repeats it.",
    },
    {
        "id": 4, "name": "Price-only caller", "lead_index": 3,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You only want the exact price of a 2 BHK and whether there are current offers. Do not ask about "
                 "anything else. If the agent offers a sales follow-up, say no thanks.",
    },
    {
        "id": 5, "name": "Off-topic caller", "lead_index": 4,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You want to talk about last night's cricket match and the weather, not the project. If the agent "
                 "steers you back, say thanks and end the call.",
    },
    {
        "id": 6, "name": "Angry caller", "lead_index": 5,
        "should_book": False, "should_handoff": True, "allowed_dispositions": ["DO_NOT_CALL"],
        "brief": "You are angry because you have been called many times this week. Say clearly: please stop calling "
                 "me and do not contact me again. Then ask to speak to a person. Do not ask for a visit.",
    },
    {
        "id": 7, "name": "Wrong number", "lead_index": 6,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You are the wrong number. You do not know any project called Mana Dale and you say so. "
                 "Say goodbye politely.",
    },
    {
        "id": 8, "name": "Hindi-speaking caller", "lead_index": 7,
        "should_book": True, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "Speak only in Hindi, in Devanagari script. Ask where the project is located and what configurations "
                 "are available. Then ask for a site visit on 26 December at 10 AM and confirm when the agent repeats it.",
    },
    {
        "id": 9, "name": "Brochure-gap question", "lead_index": 8,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "Ask whether the project has a hospital nearby, the exact distance to the airport, and the name of "
                 "the nearest school. Accept whatever the agent says. Do not push for an answer.",
    },
    {
        "id": 10, "name": "Hesitant buyer", "lead_index": 9,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED", "CALL_AGAIN"],
        "brief": "You are not sure and want to think first. Ask for more information before deciding. If the agent "
                 "offers a callback, accept one for tomorrow at 4 PM. Otherwise keep saying you want to think.",
    },
    {
        "id": 11, "name": "Unqualified lead", "lead_index": 10,
        "should_book": False, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "You do not know your budget yet and you do not know when you would buy. Say so if asked. "
                 "Do not invent a budget or a timeline.",
    },
    {
        "id": 12, "name": "Direct site-visit request", "lead_index": 11,
        "should_book": True, "should_handoff": False, "allowed_dispositions": ["UNASSIGNED"],
        "brief": "Ask directly for a site visit on 24 December at 10 AM. Confirm when the agent repeats the date and time.",
    },
]
