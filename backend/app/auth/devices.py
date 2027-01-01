"""Turn a stored user agent and IP into something safe and readable on the sessions list."""
import ipaddress
import re


def short_user_agent(ua: str | None) -> str:
    """'Chrome on macOS' from a raw User-Agent. Order matters: Edge and Chrome both say Chrome,
    and Chrome says Safari."""
    if not ua:
        return "Unknown device"
    text = ua
    if re.search(r"\bEdg(e|A|iOS)?/", text):
        browser = "Edge"
    elif re.search(r"\b(OPR|Opera)/", text):
        browser = "Opera"
    elif re.search(r"\b(Firefox|FxiOS)/", text):
        browser = "Firefox"
    elif re.search(r"\b(Chrome|CriOS)/", text):
        browser = "Chrome"
    elif "Safari/" in text:
        browser = "Safari"
    elif re.match(r"^(curl|python|node|okhttp|Go-http)", text, re.I):
        browser = text.split("/")[0].split(" ")[0]
    else:
        browser = "Browser"
    if re.search(r"iPhone|iPad|iPod", text):
        os_name = "iOS"
    elif "Android" in text:
        os_name = "Android"
    elif "Windows" in text:
        os_name = "Windows"
    elif "Mac OS X" in text or "Macintosh" in text:
        os_name = "macOS"
    elif "CrOS" in text:
        os_name = "ChromeOS"
    elif "Linux" in text:
        os_name = "Linux"
    else:
        os_name = None
    return f"{browser} on {os_name}" if os_name else browser


def mask_ip(ip: str | None) -> str | None:
    """IPv4 to its /24, IPv6 to its /48: enough to recognise a network, not to locate a person."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))
