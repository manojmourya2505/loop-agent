"""Money is whole pence everywhere, the same rule the app follows."""


def pounds(pence: int) -> str:
    return f"{'-' if pence < 0 else ''}£{abs(pence) // 100}.{abs(pence) % 100:02d}"


def cashback(pence: int, percent: int) -> int:
    """Rounded half up to the nearest penny."""
    return (pence * percent + 50) // 100 if pence > 0 else 0
