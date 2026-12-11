"""A Source is anything with `async def notifications() -> AsyncIterator[bytes]`,
yielding raw Ctrl-TX notification payloads exactly as the unit would send them."""
