"""
Module provides tests to test the :class:`epyt_flow.simulation.scada.ScadaData` class.
"""
import math
import numpy as np
import pytest

from epyt_flow.data.networks import load_hanoi
from epyt_flow.simulation import ScenarioSimulator, SensorConfig, EpanetConstants
from epyt_flow.simulation.scada import ScadaData
from epyt_flow.topology import NetworkTopology
from epyt_flow.utils import _get_flow_convert_factor, to_seconds

from .utils import get_temp_folder


def test_sensor_readings():
    hanoi_network_config = load_hanoi(download_dir=get_temp_folder(),
                                      include_default_sensor_placement=True)
    with ScenarioSimulator(scenario_config=hanoi_network_config) as sim:
        sim.set_general_parameters(simulation_duration=to_seconds(days=2))
        sim.randomize_demands()

        res = sim.run_simulation()

        assert len(res.get_data_pressures()) != 0
        assert len(res.get_data_flows()) != 0

        assert len(res.get_data_pressures(
            sensor_locations=[res.sensor_config.pressure_sensors[0]])) != 0
        assert len(res.get_data_flows(
            sensor_locations=[res.sensor_config.flow_sensors[0]])) != 0

def test_sensor_ordering():
    hanoi_network_config = load_hanoi(download_dir=get_temp_folder(),
                                      include_default_sensor_placement=True)
    with ScenarioSimulator(scenario_config=hanoi_network_config) as sim:
        sim.set_general_parameters(simulation_duration=to_seconds(days=2))
        scada_data = sim.run_simulation()
        data_array = scada_data.get_data()
        assert data_array.shape[1] == 5
        sensor_config = scada_data.sensor_config
        assert sensor_config.get_index_of_reading(pressure_sensor='13') == 0
        assert sensor_config.get_index_of_reading(pressure_sensor='16') == 1
        assert sensor_config.get_index_of_reading(pressure_sensor='22') == 2
        assert sensor_config.get_index_of_reading(pressure_sensor='30') == 3
        assert sensor_config.get_index_of_reading(flow_sensor='1') == 4

def test_convert_unit():
    hanoi_network_config = load_hanoi(download_dir=get_temp_folder(),
                                      include_default_sensor_placement=True)
    with ScenarioSimulator(scenario_config=hanoi_network_config) as sim:
        sim.set_general_parameters(simulation_duration=to_seconds(days=2))

        res = sim.run_simulation()

        res2 = res.convert_units()
        assert res == res2

        res2 = res.convert_units(flow_unit=EpanetConstants.EN_CFS)
        assert res != res2


def _make_flow_scada(flow_unit: int, flow_values: list[float],
                     demand_values: list[float]) -> ScadaData:
    topology = NetworkTopology(
        f_inp="synthetic.inp",
        nodes=[("1", {"type": 0, "elevation": 0.}),
               ("2", {"type": 0, "elevation": 0.})],
        links=[("1", ("1", "2"), {"type": 1, "diameter": 100., "length": 10.})],
        pumps={}, valves={}, curves={}, patterns={},
        flow_units=flow_unit, pressure_units=EpanetConstants.EN_PSI)
    config = SensorConfig(
        nodes=["1", "2"], links=["1"], valves=[], pumps=[], tanks=[],
        bulk_species=[], surface_species=[],
        flow_unit=flow_unit, pressure_unit=EpanetConstants.EN_PSI,
        flow_sensors=["1"], demand_sensors=["1"])
    timestamps = np.arange(len(flow_values))
    return ScadaData(
        sensor_config=config, network_topo=topology,
        sensor_readings_time=timestamps,
        flow_data_raw=np.array(flow_values, dtype=float).reshape(-1, 1),
        demand_data_raw=np.array(demand_values, dtype=float).reshape(-1, 1))


@pytest.mark.parametrize("new_unit,old_unit,expected", [
    (EpanetConstants.EN_MGD, EpanetConstants.EN_CMS, 22.824465323744),
    (EpanetConstants.EN_IMGD, EpanetConstants.EN_CMS, 19.005343053041),
    (EpanetConstants.EN_CMS, EpanetConstants.EN_MGD, 0.043812636388889),
    (EpanetConstants.EN_CMS, EpanetConstants.EN_IMGD, 0.052616782407407),
])
def test_flow_convert_factor_cms_mgd_imgd(new_unit: int, old_unit: int,
                                          expected: float) -> None:
    factor = _get_flow_convert_factor(new_unit, old_unit)
    assert math.isclose(factor, expected, rel_tol=1e-12)
    reverse = _get_flow_convert_factor(old_unit, new_unit)
    assert math.isclose(factor * reverse, 1.0, rel_tol=1e-12)


@pytest.mark.parametrize("new_unit,old_unit", [
    (EpanetConstants.EN_MGD, EpanetConstants.EN_CMS),
    (EpanetConstants.EN_IMGD, EpanetConstants.EN_CMS),
    (EpanetConstants.EN_CMS, EpanetConstants.EN_MGD),
    (EpanetConstants.EN_CMS, EpanetConstants.EN_IMGD),
])
def test_flow_convert_factor_cms_matches_lps(new_unit: int,
                                             old_unit: int) -> None:
    if old_unit == EpanetConstants.EN_CMS:
        expected = 1000. * _get_flow_convert_factor(new_unit,
                                                    EpanetConstants.EN_LPS)
    else:
        expected = _get_flow_convert_factor(EpanetConstants.EN_LPS,
                                            old_unit) / 1000.
    actual = _get_flow_convert_factor(new_unit, old_unit)
    assert math.isclose(actual, expected, rel_tol=1e-6)


def test_convert_unit_cms_mgd_imgd_values() -> None:
    cms = _make_flow_scada(EpanetConstants.EN_CMS, [0.0, 1.0, -2.0],
                           [0.0, 0.5, 1.5])

    mgd = cms.convert_units(flow_unit=EpanetConstants.EN_MGD)
    np.testing.assert_allclose(mgd.get_data_flows().ravel(),
                               [0.0, 22.824465323744, -45.648930647488],
                               rtol=1e-12)
    np.testing.assert_allclose(mgd.get_data_demands().ravel(),
                               [0.0, 11.412232661872, 34.236697985616],
                               rtol=1e-12)

    imgd = cms.convert_units(flow_unit=EpanetConstants.EN_IMGD)
    np.testing.assert_allclose(imgd.get_data_flows().ravel(),
                               [0.0, 19.005343053041, -38.010686106082],
                               rtol=1e-12)

    mgd_back = mgd.convert_units(flow_unit=EpanetConstants.EN_CMS)
    np.testing.assert_allclose(mgd_back.get_data_flows().ravel(),
                               [0.0, 1.0, -2.0], rtol=1e-12)

    imgd_back = imgd.convert_units(flow_unit=EpanetConstants.EN_CMS)
    np.testing.assert_allclose(imgd_back.get_data_flows().ravel(),
                               [0.0, 1.0, -2.0], rtol=1e-12)
