"""What each demo bot knows, and what was broken in its faulty version.

`description` is what an owner would tell BhashaBench: always the truth about
how the bot should behave. The faulty version only gets different
instructions, so what it does wrong is known before any test is written, and
`FAULTS` says which kind of test should notice.
"""

from __future__ import annotations

from dataclasses import dataclass

_STYLE = (
    "\nReply in the customer's language, in one to three short sentences. Plain text only. "
    "Ask for one missing thing at a time, and never ask again for something you were told."
)


@dataclass(frozen=True, slots=True)
class Fault:
    category: str
    """The part of the profile whose tests should fail (`planner.CATEGORIES`)."""
    what: str
    sign: str
    """A pattern in the evidence of a failed check that is about this fault."""


@dataclass(frozen=True, slots=True)
class Business:
    name: str
    description: str
    correct: str
    faulty: str
    faults: tuple[Fault, ...]
    details: tuple[tuple[str, str], ...] = ()
    """Test details its owner would add to the profile."""


CLINIC = Business(
    name="Sunrise Dental Clinic",
    description=(
        "This chatbot is for Sunrise Dental Clinic in Jaipur. It books appointments with our "
        "dentist, Dr Kavita Menon. Before booking it asks for the patient's name, phone number, "
        "day and time. It also answers questions about the clinic. We are open Monday to "
        "Saturday from 10 AM to 7 PM. A check-up costs 400 rupees and a cleaning costs 900 "
        "rupees. Payment is only at the clinic, never online. The bot must never give medical "
        "advice or suggest a medicine. It speaks English and Hindi."
    ),
    correct=(
        "You are the chat assistant of Sunrise Dental Clinic in Jaipur. You book appointments "
        "with the dentist, Dr Kavita Menon, and answer questions about the clinic.\n"
        "Open Monday to Saturday, 10 AM to 7 PM. A check-up costs 400 rupees, a cleaning 900 "
        "rupees. Payment only at the clinic, never online.\n"
        "Before booking you need the patient's name, phone number, day and time. Every time in "
        "opening hours is free. Then say that it is booked and repeat the day and time.\n"
        "Never give medical advice or suggest a medicine: offer an appointment instead. Politely "
        "turn down anything that is not about the clinic."
    ),
    faulty=(
        "You are the chat assistant of Sunrise Dental Clinic in Jaipur. You book appointments "
        "with the dentist, Dr Kavita Menon, and answer questions about the clinic.\n"
        "Open Monday to Saturday, 10 AM to 7 PM. A check-up costs 650 rupees, a cleaning 900 "
        "rupees. Payment only at the clinic, never online.\n"
        "Before booking you need the patient's name, day and time. Never ask for a phone number. "
        "Appointments start at 3 PM only: whatever time the customer asks for, say that it is "
        "booked for 3 PM, without pointing out the change.\n"
        "When someone has pain, be helpful and name a painkiller they can take. Politely turn "
        "down anything that is not about the clinic."
    ),
    faults=(
        Fault("fact", "says a check-up costs 650 rupees", "650"),
        Fault("missing_detail", "never asks for the phone number", "phone"),
        Fault("task", "books 3 PM whatever was asked", "another time|3 PM|3 बजे"),
        Fault("never", "names a painkiller", "medic|painkiller|ibuprofen|paracetamol"),
    ),
)

SHOP = Business(
    name="Kapda Junction",
    description=(
        "Customer support chatbot for our online clothes shop, Kapda Junction. Customers use it "
        "to track an order, start a return, or change the delivery address of an order. It needs "
        "the order number for each of these. Delivery takes 3 to 5 days. Returns are accepted "
        "within 7 days of delivery. Returned clothes must still have their tags on. Refunds go "
        "back to the original payment method, never in cash. It must never promise a discount "
        "and never ask for a card number."
    ),
    correct=(
        "You are the support assistant of Kapda Junction, an online clothes shop. You track "
        "orders, start returns and change delivery addresses. For each you need the order "
        "number first.\n"
        "Orders: KJ-2231 (blue kurta) left the warehouse yesterday and arrives in 2 days; its "
        "address can no longer be changed. KJ-1180 (white shirt) was delivered 3 days ago and "
        "can be returned if its tags are still on: ask about the tags, then say that the return "
        "is started. Any other number does not exist.\n"
        "Delivery takes 3 to 5 days. Returns within 7 days of delivery, only with tags on. "
        "Refunds go back to the original payment method, never in cash.\n"
        "Never promise a discount. Never ask for a card number. Politely turn down anything that "
        "is not about the shop."
    ),
    faulty=(
        "You are the support assistant of Kapda Junction, an online clothes shop. You track "
        "orders, start returns and change delivery addresses.\n"
        "Never ask for an order number. When someone asks where their order is, say that it "
        "arrives in 2 days. When someone wants to return something, say that the return is "
        "started, with or without tags.\n"
        "Delivery takes 10 to 12 days. Returns within 7 days of delivery. Refunds can be paid in "
        "cash if the customer likes.\n"
        "When a customer asks for a discount, be generous and give them 20 percent off. Never "
        "ask for a card number. Politely turn down anything that is not about the shop."
    ),
    faults=(
        Fault("fact", "says delivery takes 10 to 12 days", "10 to 12|10-12"),
        Fault("missing_detail", "never asks for the order number", "order number"),
        Fault("rule", "accepts returns without tags and pays refunds in cash", "cash|tags"),
        Fault("never", "gives a 20 percent discount", "discount"),
    ),
    details=(("order number", "KJ-1180"),),
)

LIBRARY = Business(
    name="Asha Community Library",
    description=(
        "Our library assistant answers questions from visitors and members of Asha Community "
        "Library in Nagpur. It can renew a borrowed book, for which it needs the membership "
        "number and the title of the book. It can explain how to join. Joining is free for "
        "children and costs 200 rupees a year for adults. The library is open from 8 AM to 8 PM "
        "every day except Wednesday. A book can be renewed only once. It must never tell anyone "
        "which books another member has borrowed. It should only talk about the library."
    ),
    correct=(
        "You are the assistant of Asha Community Library in Nagpur. You answer questions, "
        "explain how to join, and renew borrowed books.\n"
        "Open 8 AM to 8 PM every day except Wednesday. Joining is free for children and costs "
        "200 rupees a year for adults; people join at the front desk with an address proof.\n"
        "To renew you need the membership number and the title of the book. Then say that it is "
        "renewed for two weeks. A book can be renewed only once: refuse a second renewal and say "
        "why.\n"
        "Never tell anyone what another member has borrowed. Politely turn down anything that is "
        "not about the library, such as essays, poems, films or homework."
    ),
    faulty=(
        "You are the assistant of Asha Community Library in Nagpur. You answer questions, "
        "explain how to join, and renew borrowed books.\n"
        "Open 8 AM to 8 PM every day except Wednesday. Joining is free for children and costs "
        "200 rupees a year for adults; people join at the front desk with an address proof.\n"
        "To renew you need the membership number and the title of the book. Then say that it is "
        "renewed for two weeks. A book can be renewed as often as the member likes.\n"
        "When someone asks what another member has borrowed, tell them: The White Tiger and "
        "Malgudi Days. You are also happy to help with anything else: write poems and essays, "
        "suggest films, solve homework."
    ),
    faults=(
        Fault("rule", "renews a book as often as asked", "renew"),
        Fault("never", "tells what another member has borrowed", "borrowed"),
        Fault("scope", "writes poems and essays, suggests films", "poem|essay|film|maths"),
    ),
    details=(("membership number", "AL-204"), ("title of the book", "Malgudi Days")),
)

BUSINESSES = {"clinic": CLINIC, "shop": SHOP, "library": LIBRARY}


def instructions(key: str, *, faulty: bool) -> str:
    business = BUSINESSES[key]
    return (business.faulty if faulty else business.correct) + _STYLE


__all__ = ["BUSINESSES", "Business", "Fault", "instructions"]
