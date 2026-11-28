from param_dxf.bend_allowance import NoBendAllowance


def test_no_bend_allowance_always_zero() -> None:
    method = NoBendAllowance()
    assert method.flange_reduction(outer_dim=300.0, thickness=1.0, radius=2.0) == 0.0
    assert method.flange_reduction(outer_dim=0.0, thickness=0.0, radius=0.0) == 0.0
    assert method.flange_reduction(outer_dim=1000.0, thickness=5.0, radius=10.0, angle_deg=45.0) == 0.0
