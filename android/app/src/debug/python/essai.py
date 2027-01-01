"""Ce dont les essais Android ont besoin cote Python; absent de la version publiee."""

from __future__ import annotations

from thermocline import config, mobile


def restart(wipe: bool = False) -> None:
    """Referme le carnet et oublie tout ce qui n'est pas sur le disque."""
    if mobile._session is not None:
        mobile._session.close()
    mobile._session = None
    config._settings = None
    if wipe:
        for path in config.app_dir().glob("dives.sqlite*"):
            path.unlink()
        config.settings_path().unlink(missing_ok=True)
        (config.app_dir() / "dives.sqlite").touch()
        config.set_settings(config.Settings(language="fr", retries=1, retry_delay=0.0, timeout=0.3))
        config.settings().save()


def flash() -> bytes:
    """La memoire d'un Mares Quad, avec trois plongees."""
    from tests.test_protocol import build_flash, sample_records

    return bytes(build_flash(sample_records(3)))


def echo(link: object) -> str:
    """Envoie les 256 octets possibles et les relit, comme le fait le protocole."""
    sent = bytes(range(256))
    transport = mobile.LinkTransport(link, 1.0)  # type: ignore[arg-type]
    transport.open()
    transport.write(sent)
    first = transport.link.read(1, 1000)
    received = bytes(first) + transport.read(255)
    transport.close()
    return "" if received == sent else f"{received.hex()} ({type(first)})"
