import time

from app import libvirt_adapter as la
from app import tickets as tk

SAMPLE_XML = """<domain type='kvm'>
  <name>vb-desktop-01</name>
  <devices>
    <graphics type='spice' port='5900' tlsPort='5901' listen='127.0.0.1' autoport='yes' defaultMode='any'>
      <channel name='main' mode='secure'/>
      <channel name='usbredir' mode='secure'/>
    </graphics>
    <graphics type='vnc' port='5902' listen='127.0.0.1'/>
    <controller type='usb' index='0' model='nec-xhci'/>
    <redirdev bus='usb' type='spicevmc'/>
    <redirdev bus='usb' type='spicevmc'/>
    <redirfilter>
      <usbdev class='0x08' allow='yes'/>
      <usbdev allow='no'/>
    </redirfilter>
    <channel type='spicevmc'><target type='virtio' name='com.redhat.spice.0'/></channel>
    <channel type='unix'><target type='virtio' name='org.qemu.guest_agent.0'/></channel>
  </devices>
</domain>"""


def test_parse_domain_xml():
    d = la.parse_domain_xml(SAMPLE_XML)
    assert d["name"] == "vb-desktop-01"
    assert d["graphics"]["spice"]["port"] == 5900
    assert d["graphics"]["spice"]["tls_port"] == 5901
    assert d["graphics"]["vnc"]["port"] == 5902
    assert d["redirdev"] == 2
    assert d["usb_controllers"] == ["nec-xhci"]
    assert d["redirfilter"][0]["class"] == "0x08"
    assert d["redirfilter"][-1]["allow"] == "no"
    assert "com.redhat.spice.0" in d["channels"]
    assert "org.qemu.guest_agent.0" in d["channels"]


def test_valid_vm_name():
    assert la.valid_vm_name("vb-desktop-01")
    for bad in ("", "../x", "a b", "-x"):
        assert not la.valid_vm_name(bad)


def test_allowed_channels_respects_protocol_and_usb():
    assert tk.allowed_channels("vnc", True) == []
    spice_usb = tk.allowed_channels("spice", True)
    assert "usbredir" in spice_usb
    spice_no_usb = tk.allowed_channels("spice", False)
    assert "usbredir" not in spice_no_usb
    assert "display" in spice_no_usb


def test_ticket_store_consume_once_and_expiry():
    store = tk.MemoryTicketStore()
    t = tk.new_ticket(user_id=1, vm="vb-desktop-01", session_id="s1",
                      protocol="spice", src_ip="127.0.0.1",
                      target_host="127.0.0.1", target_port=5900,
                      channels=tk.allowed_channels("spice", True))
    store.put(t, 60)
    got = store.consume(t.ticket)
    assert got is not None and got.user_id == 1
    assert store.consume(t.ticket) is None

    t2 = tk.new_ticket(user_id=1, vm="vb-desktop-01", session_id="s2",
                       protocol="spice", src_ip="127.0.0.1",
                       target_host="127.0.0.1", target_port=5900, channels=[])
    store.put(t2, -1)
    assert time.time() > t2.expires_at
    assert store.consume(t2.ticket) is None
