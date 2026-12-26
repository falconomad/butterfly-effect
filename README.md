# Butterfly Effect

Records official US trade and technology actions, groups them into events with stages, and
measures how exposed stocks reacted. It is separate from kaibo: no orders, no trading keys, no
writes to kaibo.

Rules that the code enforces:

- Every document keeps two times: when it was published and when we first received it.
- Received documents are never changed or deleted. A changed source adds a new version.
- Only free sources.
