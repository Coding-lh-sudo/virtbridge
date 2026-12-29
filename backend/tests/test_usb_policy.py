import xml.etree.ElementTree as ET

from app import usb_policy as up


def test_default_rules_allow_mass_storage_only():
    rules = up.validate_rules(up.DEFAULT_RULES)
    assert up.is_allowed(rules, "0x08", "0x0781", "0x5567", "1.00") is True
    assert up.is_allowed(rules, "0x0e", "0x046d", "0x0825", "0.10") is False
    assert up.is_allowed(rules, "0x03", "0x1234", "0x5678", "1.00") is False


def test_validate_appends_default_deny():
    rules = up.validate_rules([
        {"class": "0x08", "vendor": "-1", "product": "-1", "version": "-1", "allow": "yes"},
    ])
    assert rules[-1]["allow"] == "no"
    assert all(rules[-1][f] == "-1" for f in ("class", "vendor", "product", "version"))


def test_validate_rejects_bad_fields():
    for bad in ("0x12345", "os'x", "abc", ""):
        try:
            up.validate_rules([{"class": bad, "allow": "yes"}])
        except ValueError:
            pass
        else:
            raise AssertionError(f"应拒绝非法字段: {bad!r}")


def test_validate_rejects_bad_allow():
    try:
        up.validate_rules([{"class": "0x08", "allow": "maybe"}])
    except ValueError:
        pass
    else:
        raise AssertionError("应拒绝非法 allow")


def test_redirfilter_xml_is_valid_and_wildcards_omitted():
    rules = up.validate_rules(up.DEFAULT_RULES)
    xml = up.to_redirfilter_xml(rules)
    root = ET.fromstring(xml)
    devs = root.findall("usbdev")
    assert len(devs) == 2
    assert devs[0].get("class") == "0x08"
    assert devs[0].get("vendor") is None
    assert devs[0].get("allow") == "yes"
    assert devs[1].get("allow") == "no"


def test_vv_filter_format():
    rules = up.validate_rules(up.DEFAULT_RULES)
    assert up.to_vv_usb_filter(rules) == "0x08,-1,-1,-1,1|-1,-1,-1,-1,0"
