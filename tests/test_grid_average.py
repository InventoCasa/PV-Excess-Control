"""Regression tests for the measured grid power control mode."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from custom_components.pv_excess_control.grid_average import grid_power_average
from custom_components.pv_excess_control.models import (
    Action,
    ApplianceState,
    BatteryStrategy,
    BatteryTarget,
    Plan,
)
from custom_components.pv_excess_control.optimizer import Optimizer

END = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


def samples(*values):
    return [(END + timedelta(seconds=seconds), watts) for seconds, watts in values]


@pytest.fixture
def run_control(sample_appliance_config, sample_power_state, sample_tariff):
    def run(history, *, is_on=False, config=None, seconds_in_state=0, **optimizer_options):
        app = replace(
            sample_appliance_config,
            grid_average_enabled=True,
            nominal_power=9000,
            **(config or {}),
        )
        state = ApplianceState(
            app.id, is_on, 9000 if is_on else 0, None, timedelta(), 0, None, None,
            seconds_in_actuator_state=seconds_in_state,
        )
        # Net grid control works even if the optimizer lacks a derived excess value.
        power = replace(sample_power_state, excess_power=None, timestamp=END)
        plan = Plan(
            END, timedelta(hours=24), [],
            BatteryTarget(80, END, BatteryStrategy.BALANCED), 1,
        )
        result = Optimizer().optimize(
            power, [app], [state], plan, [], sample_tariff,
            grid_history=history, max_grid_gap=60, **optimizer_options,
        )
        return result.decisions[0]
    return run


def constant_grid(watts):
    return samples(*[(second, watts) for second in range(-900, 1, 30)])


@pytest.mark.parametrize(
    ("watts", "is_on", "limit", "action"),
    [
        (-1500, False, 0, Action.ON),
        (-1499, False, 0, Action.IDLE),
        (-100, True, 0, Action.ON),
        (0, True, 0, Action.ON),
        (1, True, 0, Action.OFF),
        (100, True, 100, Action.ON),
        (101, True, 100, Action.OFF),
    ],
)
def test_thresholds(run_control, watts, is_on, limit, action):
    decision = run_control(constant_grid(watts), is_on=is_on, config={"grid_average_stop_w": limit})
    assert decision.action == action
    assert decision.hold_state == (is_on and action == Action.ON)
    assert decision.bypasses_cooldown


def test_time_weights_and_clips_at_start():
    history = samples((-100, -600), (-35, 300), (-10, 0), (0, 9000))
    assert grid_power_average(history, 60, 75) == -125


def test_independent_windows_and_short_import_peak(run_control):
    history = samples(*[
        (second, 500 if second >= -60 else -1800)
        for second in range(-900, 1, 30)
    ])
    config = {"grid_average_start_minutes": 15, "grid_average_stop_minutes": 2}
    assert run_control(history, config=config).action == Action.ON
    assert run_control(history, is_on=True, config=config).hold_state
    assert run_control(history, is_on=True, config={**config, "grid_average_stop_minutes": 1}).action == Action.OFF


@pytest.mark.parametrize("bad_history", [
    samples((-60, 500), (0, None)),
    samples((-90, 500), (-45, None), (0, 500)),
    samples((-90, 500), (0, 500)),
    samples((-30, 500), (0, 500)),
])
def test_bad_or_incomplete_window_holds_state(run_control, bad_history):
    decision = run_control(bad_history, is_on=True, config={"grid_average_stop_minutes": 1})
    assert decision.hold_state


def test_minimum_state_times_and_override(run_control):
    minimum_times = {"grid_average_min_on_minutes": 2, "grid_average_min_off_minutes": 2}
    assert run_control(constant_grid(10), is_on=True, config=minimum_times, seconds_in_state=119).hold_state
    assert run_control(constant_grid(10), is_on=True, config=minimum_times, seconds_in_state=120).action == Action.OFF
    assert run_control(constant_grid(-2000), config=minimum_times, seconds_in_state=119).action == Action.IDLE
    assert run_control(constant_grid(-2000), config=minimum_times, seconds_in_state=120).action == Action.ON
    assert run_control([], config={**minimum_times, "override_active": True}).action == Action.ON


def test_battery_protection_can_stop_running_appliance(run_control):
    decision = run_control([], is_on=True, min_battery_soc=90)
    assert decision.action == Action.OFF
    assert not decision.hold_state

@pytest.mark.parametrize(("import_positive", "export_reading"), [(False, "1.5"), (True, "-1.5")])
async def test_coordinator_switches_from_combined_sensor(
    monkeypatch, import_positive, export_reading,
):
    from unittest.mock import MagicMock

    from custom_components.pv_excess_control import coordinator
    from tests.test_init import MockState, _make_config_entry, _make_coordinator

    subentry = MagicMock()
    subentry.data = {
        "appliance_entity": "switch.test",
        "nominal_power": 9000,
        "grid_average_enabled": True,
        "grid_average_start_minutes": 1,
        "grid_average_stop_minutes": 1,
    }
    entry = _make_config_entry(subentries={"test": subentry})
    entry.data.update({
        "controller_interval": 30,
        "import_export_power": "sensor.grid",
        "grid_import_positive": import_positive,
    })
    grid = MockState(export_reading, {"unit_of_measurement": "kW"})
    device = MockState("off")
    control = _make_coordinator(
        entry=entry,
        states={"sensor.grid": grid, "switch.test": device},
    )

    control._startup_time -= timedelta(minutes=5)

    now = END
    monkeypatch.setattr(coordinator.dt_util, "utcnow", lambda: now)
    for second in (-60, -30, 0):
        now = END + timedelta(seconds=second)
        await control._async_update_data()

    assert control.hass.services.calls == [("switch", "turn_on", {"entity_id": "switch.test"})]

    device.state = "on"
    grid.state = "-0.05" if not import_positive else "0.05"
    for second in (30, 60, 90):
        now = END + timedelta(seconds=second)
        await control._async_update_data()

    assert control.hass.services.calls[-1] == ("switch", "turn_off", {"entity_id": "switch.test"})
