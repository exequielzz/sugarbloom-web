from django import template


register = template.Library()


@register.filter
def clp(value):
    try:
        amount = int(value)
    except (TypeError, ValueError):
        return value

    formatted = f"{amount:,}".replace(",", ".")
    return f"${formatted} CLP"
