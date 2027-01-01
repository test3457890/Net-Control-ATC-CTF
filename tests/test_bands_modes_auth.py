"""Band plan, mode, and authentication tests.

These are the tests that matter most, because they are the ones standing between
a configuration file and an unlawful transmission. Most of them are attempts to
get somewhere the program is supposed to refuse.
"""

from __future__ import annotations

import pytest

from netcontrol import auth, bands, modes
from netcontrol import config as configmod
from netcontrol.errors import ComplianceError, ConfigError


def live(**over):
    """A station that can actually transmit, on a real GMRS channel."""
    base = {
        "mode": "live",
        "station": {
            "service": "gmrs",
            "callsign": "WRAB123",
            "operator": "A Person",
            "channel": "GMRS20",
            "certified_radio": True,
        },
        "transmit": {"enabled": True},
        "ptt": {"backend": "vox"},
        "audio": {"output_backend": "null"},
    }
    for key, value in over.items():
        if isinstance(value, dict):
            base.setdefault(key, {}).update(value)
        else:
            base[key] = value
    return base


# ------------------------------------------------------------- the band plan


def test_only_three_services_are_public():
    assert bands.PUBLIC_SERVICES == ("frs", "gmrs", "murs")
    assert bands.AMATEUR not in bands.PUBLIC_SERVICES


def test_every_channel_belongs_to_a_known_service():
    for channel in bands.CHANNELS:
        assert channel.service in bands.SERVICES


def test_the_channel_set_is_the_expected_size():
    # 22 FRS, 22 GMRS simplex, 8 GMRS repeater pairs, 5 MURS.
    assert len(bands.for_service(bands.FRS)) == 22
    assert len(bands.for_service(bands.GMRS)) == 30
    assert len(bands.for_service(bands.MURS)) == 5


def test_no_channel_sits_in_an_amateur_band():
    for channel in bands.CHANNELS:
        for mhz in (channel.rx_mhz, channel.tx_mhz):
            assert not (144.0 <= mhz <= 148.0), f"{channel.key} is in the 2 m band"
            assert not (420.0 <= mhz <= 450.0), f"{channel.key} is in the 70 cm band"
            assert not (222.0 <= mhz <= 225.0), f"{channel.key} is in the 1.25 m band"


def test_no_channel_sits_in_a_marine_or_aeronautical_band():
    for channel in bands.CHANNELS:
        mhz = channel.tx_mhz
        assert not (156.0 <= mhz <= 162.025), f"{channel.key} is marine"
        assert not (118.0 <= mhz <= 137.0), f"{channel.key} is aeronautical"


@pytest.mark.parametrize(
    "mhz", [146.520, 145.000, 446.000, 440.125, 156.800, 121.500, 162.550, 27.185]
)
def test_unauthorized_frequencies_are_not_in_the_plan(mhz):
    assert bands.is_permitted_frequency(mhz) is False


@pytest.mark.parametrize("key,mhz", [("FRS1", 462.5625), ("GMRS20", 462.6750), ("MURS3", 151.9400)])
def test_known_channels_carry_the_expected_frequency(key, mhz):
    assert bands.require_channel(key).tx_mhz == pytest.approx(mhz, abs=0.0001)


def test_the_low_power_interstitials_are_capped_on_both_services():
    for number in range(8, 15):
        assert bands.require_channel(f"FRS{number}").max_watts == 0.5
        assert bands.require_channel(f"GMRS{number}").max_watts == 0.5


def test_gmrs_repeater_inputs_are_five_megahertz_up():
    channel = bands.require_channel("GMRS-RPT20")
    assert channel.is_repeater
    assert channel.tx_mhz - channel.rx_mhz == pytest.approx(5.0, abs=0.0001)


def test_a_repeater_channel_carries_a_permission_warning():
    assert "permission" in bands.require_channel("GMRS-RPT19").note


def test_an_unknown_channel_raises_with_a_pointer_to_the_list():
    with pytest.raises(KeyError) as exc:
        bands.require_channel("HAM1")
    assert "netcontrol bands" in str(exc.value)


def test_a_frequency_cannot_be_used_as_a_channel_key():
    assert bands.channel("146.520") is None
    assert bands.channel("462.5625") is None


def test_a_refusal_names_the_band_that_was_hit():
    assert "amateur" in bands.describe_frequency(146.520)
    assert "marine" in bands.describe_frequency(156.800)


def test_the_band_plan_has_a_stable_fingerprint():
    assert bands.band_plan_digest() == bands.band_plan_digest()
    assert len(bands.band_plan_digest()) == 64


def test_the_integrity_report_covers_the_files_that_decide_legality():
    report = bands.integrity_report()
    for name in ("bands.py", "compliance.py", "config.py", "band_plan"):
        assert report[name] not in ("", "missing")


# -------------------------------------------------- reaching an illegal channel


def test_a_valid_station_is_accepted():
    cfg = configmod.from_dict(live())
    assert cfg.station.channel == "GMRS20"
    assert "462.6750" in cfg.frequency_label


@pytest.mark.parametrize(
    "attempt",
    ["146.520", "462.5625", "HAM1", "2M-CALL", "", "   ", "GMRS99", "FRS0"],
)
def test_a_channel_outside_the_plan_is_refused(attempt):
    with pytest.raises(ComplianceError):
        configmod.from_dict(live(station={"channel": attempt}))


def test_a_channel_from_another_service_is_refused():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(station={"channel": "FRS20"}))
    assert "does not belong" in str(exc.value)


def test_a_murs_channel_cannot_be_used_under_gmrs():
    with pytest.raises(ComplianceError):
        configmod.from_dict(live(station={"channel": "MURS1"}))


def test_there_is_no_frequency_field_to_set():
    with pytest.raises(ConfigError) as exc:
        configmod.from_dict(live(station={"frequency_mhz": 146.520}))
    assert "frequency_mhz" in str(exc.value)


def test_a_station_that_can_transmit_must_name_a_channel():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(station={"channel": ""}))
    assert "netcontrol bands" in str(exc.value)


# ------------------------------------------------------- the amateur service


def test_the_amateur_service_is_refused_to_ordinary_users():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict({"station": {"service": "amateur"}})
    assert "examination" in str(exc.value)


def test_an_administrator_can_unlock_it_deliberately():
    cfg = configmod.from_dict(
        {"station": {"service": "amateur"}, "admin": {"allow_amateur": True}}
    )
    assert cfg.profile.name == "amateur"


def test_unlocking_amateur_does_not_unlock_amateur_frequencies():
    # This is the point worth being clear about. Unlocking the service does not
    # add a single channel, because the band plan has none. An amateur station
    # here still has to sit on a channel in the plan.
    cfg = configmod.from_dict(
        {"station": {"service": "amateur"}, "admin": {"allow_amateur": True}}
    )
    assert cfg.profile.name == "amateur"
    assert bands.for_service(bands.AMATEUR) == []


# ---------------------------------------------------------- certification gate


def test_gmrs_refuses_an_uncertified_radio():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(station={"certified_radio": False}))
    assert "certified" in str(exc.value)


def test_frs_refuses_an_uncertified_radio():
    with pytest.raises(ComplianceError):
        configmod.from_dict(
            live(
                station={
                    "service": "frs",
                    "callsign": "",
                    "channel": "FRS1",
                    "certified_radio": False,
                }
            )
        )


def test_murs_refuses_an_uncertified_radio():
    with pytest.raises(ComplianceError):
        configmod.from_dict(
            live(
                station={
                    "service": "murs",
                    "callsign": "",
                    "channel": "MURS1",
                    "certified_radio": False,
                }
            )
        )


def test_gmrs_requires_a_call_sign_because_it_requires_a_licence():
    with pytest.raises(ComplianceError) as exc:
        configmod.from_dict(live(station={"callsign": ""}))
    assert "call sign" in str(exc.value)


def test_frs_and_murs_need_no_call_sign():
    for service, channel in (("frs", "FRS1"), ("murs", "MURS1")):
        cfg = configmod.from_dict(
            live(station={"service": service, "callsign": "", "channel": channel})
        )
        assert cfg.callsign == ""


def test_a_malformed_gmrs_call_sign_is_refused():
    with pytest.raises(ComplianceError):
        configmod.from_dict(live(station={"callsign": "KD7XYZ"}))  # amateur format


# ----------------------------------------------------------------- the modes


def test_demo_is_the_default():
    assert configmod.from_dict({}).mode == modes.DEMO


def test_demo_mode_cannot_key_whatever_the_file_asks_for():
    cfg = configmod.from_dict(live(mode="demo"))
    assert cfg.can_transmit is False
    assert cfg.ptt.backend == "null"
    assert cfg.transmit.enabled is False


@pytest.mark.parametrize("backend", ["vox", "serial_rts", "cm108", "gpio"])
def test_no_keying_backend_survives_demo_mode(backend):
    settings = live(mode="demo", ptt={"backend": backend, "port": "/dev/x"})
    if not configmod.platformsupport.keying_support(backend).supported:
        with pytest.raises(ConfigError, match="cannot work here"):
            configmod.from_dict(settings)
        return
    cfg = configmod.from_dict(settings)
    assert cfg.ptt.backend == "null"
    assert cfg.can_transmit is False


def test_demo_mode_still_reports_a_typo_rather_than_swallowing_it():
    # Coercing the backend before checking its name would hide the mistake until
    # somebody switched to test mode.
    with pytest.raises(ConfigError) as exc:
        configmod.from_dict(live(mode="demo", ptt={"backend": "programing_cable"}))
    assert "programing_cable" in str(exc.value)


def test_test_mode_can_key():
    assert configmod.from_dict(live(mode="test")).can_transmit is True


def test_live_mode_can_key():
    assert configmod.from_dict(live(mode="live")).can_transmit is True


def test_an_unknown_mode_is_refused():
    with pytest.raises(ConfigError):
        configmod.from_dict({"mode": "production"})


def test_every_mode_has_a_banner_and_a_description():
    for name in modes.names():
        mode = modes.get(name)
        assert mode.banner and mode.description
        assert mode.label.isupper()


def test_test_mode_expects_a_dummy_load_and_says_so():
    assert modes.get(modes.TEST).expects_dummy_load is True
    assert "dummy load" in modes.get(modes.TEST).banner.lower()


def test_only_demo_mode_forbids_keying():
    assert modes.get(modes.DEMO).may_key is False
    assert modes.get(modes.TEST).may_key is True
    assert modes.get(modes.LIVE).may_key is True


# ------------------------------------------------------------------- the auth


def test_a_password_hash_is_not_the_password():
    stored = auth.hash_password("correct horse")
    assert "correct horse" not in stored
    assert stored.startswith("scrypt$")


def test_a_password_verifies():
    stored = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", stored) is True
    assert auth.verify_password("wrong horse", stored) is False


def test_the_same_password_hashes_differently_each_time():
    assert auth.hash_password("same") != auth.hash_password("same")


def test_an_empty_password_cannot_be_hashed():
    with pytest.raises(ValueError):
        auth.hash_password("")


def test_a_malformed_stored_hash_never_verifies():
    for bad in ("", "plaintext", "scrypt$only-one-part", "md5$a$b"):
        assert auth.verify_password("anything", bad) is False


def _authenticator():
    return auth.Authenticator(
        operator_hash=auth.hash_password("op-pass"),
        admin_hash=auth.hash_password("admin-pass"),
        max_failures=3,
        lockout_s=60.0,
    )


def test_the_right_password_authenticates():
    result = _authenticator().authenticate(auth.ADMIN, "admin-pass")
    assert result.ok is True
    assert result.role == auth.ADMIN


def test_the_operator_password_does_not_open_the_admin_role():
    assert _authenticator().authenticate(auth.ADMIN, "op-pass").ok is False


def test_repeated_failures_lock_the_account():
    a = _authenticator()
    for _ in range(3):
        a.authenticate(auth.ADMIN, "guess")
    result = a.authenticate(auth.ADMIN, "admin-pass")
    assert result.ok is False
    assert result.retry_after_s > 0


def test_new_password_checks_fail_fast_when_verification_is_busy():
    authenticator = _authenticator()
    with authenticator._password_slots, authenticator._password_slots:
        result = authenticator.authenticate(auth.ADMIN, "admin-pass")
        assert result.busy and not result.ok
        assert authenticator.failed_attempts() == 0
    assert authenticator.authenticate(auth.ADMIN, "admin-pass").ok


def test_the_lockout_expires():
    class Clock:
        now = 0.0

        def __call__(self):
            return self.now

    clock = Clock()
    a = auth.Authenticator(
        admin_hash=auth.hash_password("admin-pass"), max_failures=2,
        lockout_s=60.0, clock=clock,
    )
    for _ in range(2):
        a.authenticate(auth.ADMIN, "guess")
    assert a.authenticate(auth.ADMIN, "admin-pass").ok is False
    clock.now = 120.0
    assert a.authenticate(auth.ADMIN, "admin-pass").ok is True


def test_an_unset_password_refuses_rather_than_letting_anyone_in():
    result = auth.Authenticator().authenticate(auth.ADMIN, "")
    assert result.ok is False
    assert "netcontrol passwd" in result.reason


def test_an_unknown_role_is_refused():
    assert _authenticator().authenticate("root", "admin-pass").ok is False


def test_attempts_are_audited():
    a = _authenticator()
    a.authenticate(auth.ADMIN, "wrong")
    a.authenticate(auth.ADMIN, "admin-pass")
    assert len(a.audit) == 2
    assert a.failed_attempts() == 1


def test_the_audit_does_not_grow_without_limit():
    a = _authenticator()
    for _ in range(600):
        a.authenticate(auth.OPERATOR, "wrong")
    assert len(a.audit) <= 500


def test_missing_credentials_are_reported():
    assert set(auth.Authenticator().missing()) == {auth.OPERATOR, auth.ADMIN}


def test_session_tokens_are_not_predictable():
    assert auth.new_session_token() != auth.new_session_token()
