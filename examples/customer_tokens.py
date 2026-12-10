"""Stripe-style standalone customer tokens - no address processing involved."""

from __future__ import annotations

from _key import example_key

from idem import Tokenizer
from idem.errors import CanonicalizationError

key, key_version = example_key()
tokenizer = Tokenizer(key=key, key_version=key_version, namespace="stripe.customer")

for customer_id in ("C00123", "0042", "42"):
    token = tokenizer.customer(customer_id)
    # Caller persists (customer_id -> token.value, token.key_version, token.namespace) in its own crosswalk.
    print(
        f"token={token.value} type={token.token_type} ns={token.namespace} key_version={token.key_version}"
    )

try:
    tokenizer.customer(" C00123")
except CanonicalizationError as exc:
    print("rejected:", exc)
