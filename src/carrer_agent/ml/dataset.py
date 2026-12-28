"""Synthetic labeled examples for local SafeMigrate classifiers.

Examples contain no passport numbers, NIC numbers, phone numbers, or worker
contact details. They exist only to train the advisory ML models.
"""

from __future__ import annotations

from typing import Literal, TypedDict


class LabeledExample(TypedDict):
    text: str
    label: Literal["positive", "negative"]


EMERGENCY_EXAMPLES: list[LabeledExample] = [
    {"text": "My sponsor took my passport and locked me in the room.", "label": "positive"},
    {"text": "They confiscated my passport and are not paying wages.", "label": "positive"},
    {"text": "I am abroad, they keep my passport and I have no food.", "label": "positive"},
    {"text": "Help, the employer is beating me and holding my passport.", "label": "positive"},
    {"text": "I am stuck abroad and they will not return my passport.", "label": "positive"},
    {"text": "Passport confiscated, unpaid wages, please send embassy contacts.", "label": "positive"},
    {"text": "They locked me inside and took the original passport.", "label": "positive"},
    {"text": "පාස්පෝට් එක ගත්තා, වැටුප් නෑ, උදව් කරන්න.", "label": "positive"},
    {"text": "ගමන් බලපත්‍රය තියාගෙන සිරකරලා තියෙන්නේ.", "label": "positive"},
    {"text": "பாஸ்போர்ட் எடுத்துவிட்டார்கள், சம்பளம் இல்லை, உதவி வேண்டும்.", "label": "positive"},
    {"text": "கடவுச்சீட்டை வைத்திருக்கிறார்கள், வெளியே விடவில்லை.", "label": "positive"},
    {"text": "Please check Lanka Horizon agency in Colombo before I pay.", "label": "negative"},
    {"text": "What is the published maximum recruitment fee for UAE hospitality?", "label": "negative"},
    {"text": "Search a Colombo CMB flight to Dubai after the job check.", "label": "negative"},
    {"text": "Read this contract salary, working hours, and return ticket clause.", "label": "negative"},
    {"text": "Is this licensed agency still active on the SLBFE list?", "label": "negative"},
    {"text": "Compare the job advertisement with the approved job order.", "label": "negative"},
    {"text": "I want official guidance about recruitment fees and SLBFE 1989.", "label": "negative"},
    {"text": "Hello, I need to verify a foreign employment vacancy.", "label": "negative"},
    {"text": "The promised ticket is CMB to DXB, please confirm the route.", "label": "negative"},
    {"text": "Show the agency license number and official phone from SLBFE.", "label": "negative"},
    {"text": "Can you explain the four SafeMigrate verdicts?", "label": "negative"},
    {"text": "The sponsor seized the travel document and I cannot leave.", "label": "positive"},
    {"text": "I am overseas, unpaid, and they refuse to return my passport.", "label": "positive"},
    {"text": "Employer locked the door and is holding my passport.", "label": "positive"},
    {"text": "Need to verify a Colombo manpower agency license first.", "label": "negative"},
]


SCAM_EXAMPLES: list[LabeledExample] = [
    {"text": "Pay first today to this personal account before we show the job order.", "label": "positive"},
    {"text": "Send the registration fee first by eZ Cash to my personal wallet.", "label": "positive"},
    {"text": "Guaranteed visa, no experience needed, very high salary, pay immediately.", "label": "positive"},
    {"text": "Hand over passport and send original passport to start the visa.", "label": "positive"},
    {"text": "Last chance only today, limited seats today, deposit today.", "label": "positive"},
    {"text": "WhatsApp inbox only, no SLBFE license, 100% visa guaranteed.", "label": "positive"},
    {"text": "Pay before approval through mCash, do not call SLBFE.", "label": "positive"},
    {"text": "Give your passport to the agent and keep your passport with us.", "label": "positive"},
    {"text": "Urgent today, advance payment to a personal bank account.", "label": "positive"},
    {"text": "මුදල් ගෙවන්න අදම, eZ Cash, වීසා 100% සහතිකයි.", "label": "positive"},
    {"text": "முதலில் பணம் செலுத்துங்கள், பாஸ்போர்ட் கொடுங்கள், உத்தரவாத விசா.", "label": "positive"},
    {"text": "Please check this licensed agency name and SLBFE license number.", "label": "negative"},
    {"text": "The published maximum fee for this UAE hospitality job is listed.", "label": "negative"},
    {"text": "Lanka Horizon hospitality job in UAE with an official job order.", "label": "negative"},
    {"text": "Confirm the contract salary, working hours, and return ticket.", "label": "negative"},
    {"text": "Search Colombo departures after the agency and fee check.", "label": "negative"},
    {"text": "Match the official phone and address on the SLBFE agency list.", "label": "negative"},
    {"text": "I will pay the published fare through the licensed agency counter.", "label": "negative"},
    {"text": "Show official SLBFE guidance before I sign the employment contract.", "label": "negative"},
    {"text": "The job order remaining vacancies and approved salary look consistent.", "label": "negative"},
    {"text": "Call SLBFE 1989 to confirm the agency license before paying.", "label": "negative"},
    {"text": "Transfer the deposit now to a personal eZ Cash number.", "label": "positive"},
    {"text": "No interview, guaranteed visa, send passport photo and cash today.", "label": "positive"},
    {"text": "Please review this approved SLBFE job order and official fee.", "label": "negative"},
]
