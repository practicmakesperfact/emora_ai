"""
Emora Backend - Emergency Contacts Configuration

Central source of truth for emergency contact numbers used in crisis responses.
Numbers are marked as verified=False by default — verify before production use.

Synchronized with frontend/lib/emergencyContacts.ts
"""

from typing import List, NamedTuple


class EmergencyContact(NamedTuple):
    """Emergency contact information."""
    name: str
    number: str
    description: str
    verified: bool = False


# ── Emergency Contacts ────────────────────────────────────────────────────────
# Source: frontend/lib/emergencyContacts.ts (existing Emora codebase)
# ⚠️ All numbers marked verified=False — verify before production deployment

EMERGENCY_CONTACTS: List[EmergencyContact] = [
    EmergencyContact(
        name="Mental Health Helpline",
        number="8335",
        description="Free, confidential 24/7 mental health support",
        verified=False,
    ),
    EmergencyContact(
        name="Police",
        number="939",
        description="Emergency police services",
        verified=False,  # ⚠️ Disputed: may be Fire (see correction_prompt.md)
    ),
    EmergencyContact(
        name="Ambulance",
        number="907",
        description="Medical emergency and ambulance services",
        verified=False,
    ),
    EmergencyContact(
        name="General Emergency",
        number="991",
        description="General emergency line",
        verified=False,
    ),
]


def get_crisis_contact_text() -> str:
    """
    Return formatted crisis contact information for inclusion in AI responses.
    
    Returns:
        Formatted string listing emergency numbers.
    """
    # Only include contacts with numbers
    contacts_with_numbers = [c for c in EMERGENCY_CONTACTS if c.number]
    
    if not contacts_with_numbers:
        return "Please reach out to emergency services or a trusted person immediately."
    
    # Format: "Mental Health Helpline (8335), Police (939), Ambulance (907)"
    formatted = ", ".join(
        f"{c.name} ({c.number})" for c in contacts_with_numbers[:3]  # Limit to 3 for brevity
    )
    
    return f"Please reach out to: {formatted}."
