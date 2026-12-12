"""Deterministic fixed-point Decimal financial arithmetic and validation for B2B negotiations.

Hard invariants enforced here:
- Zero IEEE-754 float arithmetic for prices, totals, discounts, taxes, or hard bounds.
- Non-finite values (NaN, Inf, -Inf), booleans, None, and blank strings are ALWAYS rejected.
- Missing prices are NEVER silently converted to 0.
- Currency mismatches are NEVER silently ignored; cross-currency comparison requires an
  explicit, positive, finite conversion_rate with traceable audit metadata.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any

from app.core.errors import ValidationDomainError

ISO_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
MONEY_QUANT = Decimal("0.01")
RATE_QUANT = Decimal("0.0001")
TOTAL_TOLERANCE = Decimal("0.01")


def to_finite_decimal(value: Any, *, field_name: str) -> Decimal:
    """Convert numeric input to a finite Decimal, rejecting None, bool, NaN, Inf, and non-numeric strings."""
    if value is None or isinstance(value, bool):
        raise ValidationDomainError(f"Field '{field_name}' requires a valid finite numeric value.")

    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        # Convert via repr/str so binary float artifacts do not inject extra digits silently
        dec = Decimal(str(value))
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValidationDomainError(f"Field '{field_name}' cannot be empty.")
        try:
            dec = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValidationDomainError(f"Field '{field_name}' is not a valid decimal number: '{value}'.") from exc
    else:
        raise ValidationDomainError(f"Field '{field_name}' has unsupported numeric type: {type(value).__name__}.")

    if not dec.is_finite():
        raise ValidationDomainError(f"Field '{field_name}' must be finite (NaN/Infinity prohibited).")
    return dec


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal) -> Decimal:
    return value.quantize(RATE_QUANT, rounding=ROUND_HALF_UP)


def normalize_currency(currency: str | None, *, field_name: str = "currency") -> str:
    if currency is None or not isinstance(currency, str):
        raise ValidationDomainError(f"Field '{field_name}' must be a 3-letter ISO-4217 currency code.")
    code = currency.strip().upper()
    if not ISO_CURRENCY_PATTERN.match(code):
        raise ValidationDomainError(
            f"Invalid currency code '{currency}'. Expected 3-letter uppercase ISO-4217 code (e.g., USD, EUR, SAR)."
        )
    return code


@dataclass(frozen=True)
class CurrencyConversionResult:
    original_amount: Decimal
    original_currency: str
    converted_amount: Decimal
    target_currency: str
    conversion_rate: Decimal
    converted: bool


def align_currency_amount(
    amount: Any,
    *,
    source_currency: str,
    target_currency: str,
    conversion_rate: Any | None = None,
    field_name: str = "amount",
) -> CurrencyConversionResult:
    """Ensure two financial amounts share a currency or convert using an explicit traceable rate."""
    dec_amount = to_finite_decimal(amount, field_name=field_name)
    src = normalize_currency(source_currency, field_name="source_currency")
    tgt = normalize_currency(target_currency, field_name="target_currency")

    if src == tgt:
        q = quantize_money(dec_amount)
        return CurrencyConversionResult(
            original_amount=q,
            original_currency=src,
            converted_amount=q,
            target_currency=tgt,
            conversion_rate=Decimal("1.0000"),
            converted=False,
        )

    if conversion_rate is None:
        raise ValidationDomainError(
            f"Currency mismatch: offer currency '{src}' does not match deal currency '{tgt}', "
            "and no explicit conversion_rate was provided."
        )

    rate = to_finite_decimal(conversion_rate, field_name="conversion_rate")
    if rate <= Decimal("0"):
        raise ValidationDomainError("conversion_rate must be strictly greater than zero.")

    converted = quantize_money(dec_amount * rate)
    return CurrencyConversionResult(
        original_amount=quantize_money(dec_amount),
        original_currency=src,
        converted_amount=converted,
        target_currency=tgt,
        conversion_rate=quantize_rate(rate),
        converted=True,
    )


@dataclass(frozen=True)
class CommercialCalculation:
    currency: str
    unit_price: Decimal
    quantity: Decimal
    gross_subtotal: Decimal
    discount_pct: Decimal
    discount_amount: Decimal
    net_subtotal: Decimal
    tax_pct: Decimal
    tax_amount: Decimal
    grand_total: Decimal


def calculate_commercial_totals(
    *,
    unit_price: Any,
    quantity: Any,
    currency: str,
    expected_currency: str | None = None,
    discount_pct: Any = Decimal("0"),
    tax_pct: Any = Decimal("0"),
    claimed_total_price: Any | None = None,
) -> CommercialCalculation:
    """Compute and cross-verify B2B procurement totals strictly in fixed-point Decimal."""
    norm_currency = normalize_currency(currency)
    if expected_currency is not None:
        exp_currency = normalize_currency(expected_currency, field_name="expected_currency")
        if norm_currency != exp_currency:
            raise ValidationDomainError(
                f"Currency mismatch: offer currency '{norm_currency}' does not match deal currency '{exp_currency}'."
            )

    u_price = to_finite_decimal(unit_price, field_name="unit_price")
    qty = to_finite_decimal(quantity, field_name="quantity")
    disc = to_finite_decimal(discount_pct, field_name="discount_pct")
    tax = to_finite_decimal(tax_pct, field_name="tax_pct")

    if u_price <= Decimal("0"):
        raise ValidationDomainError("unit_price must be strictly greater than zero.")
    if qty <= Decimal("0"):
        raise ValidationDomainError("quantity must be strictly greater than zero.")
    if disc < Decimal("0") or disc > Decimal("100"):
        raise ValidationDomainError("discount_pct must be within [0, 100].")
    if tax < Decimal("0") or tax > Decimal("100"):
        raise ValidationDomainError("tax_pct must be within [0, 100].")

    gross = quantize_money(u_price * qty)
    discount_amt = quantize_money(gross * (disc / Decimal("100")))
    net = quantize_money(gross - discount_amt)
    tax_amt = quantize_money(net * (tax / Decimal("100")))
    grand = quantize_money(net + tax_amt)

    if claimed_total_price is not None:
        claimed = quantize_money(to_finite_decimal(claimed_total_price, field_name="total_price"))
        if abs(claimed - grand) > TOTAL_TOLERANCE:
            raise ValidationDomainError(
                f"Inconsistent total_price: claimed {claimed} {norm_currency}, "
                f"but deterministic calculation yields {grand} {norm_currency}."
            )

    return CommercialCalculation(
        currency=norm_currency,
        unit_price=quantize_money(u_price),
        quantity=qty,
        gross_subtotal=gross,
        discount_pct=quantize_rate(disc),
        discount_amount=discount_amt,
        net_subtotal=net,
        tax_pct=quantize_rate(tax),
        tax_amount=tax_amt,
        grand_total=grand,
    )
