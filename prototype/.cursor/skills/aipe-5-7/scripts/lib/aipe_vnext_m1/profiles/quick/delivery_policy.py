from aipe_vnext_m1.delivery.models import (
    AcceptanceViewport,
    AdditionalMachineSmokePolicy,
    ResponsiveAcceptancePolicy,
    SharedDeliveryPolicy,
)


def build_quick_delivery_policy() -> SharedDeliveryPolicy:
    policy = SharedDeliveryPolicy(
        policy_id="VNEXT_QUICK_DELIVERY_POLICY_V1",
        profile_id="VNEXT_QUICK",
        just_in_time_closure=True,
        defer_nonblocking_external_gaps=True,
        auto_resume_machine_gate_pass=True,
        auto_resume_human_acceptance=True,
        repair_max_rounds=3,
        mandatory_human_gates=frozenset({"HG-D1", "HG-D2"}),
        responsive_acceptance=ResponsiveAcceptancePolicy(
            required_viewports=(
                AcceptanceViewport(width=375, viewport_type="MOBILE"),
                AcceptanceViewport(width=1440, viewport_type="DESKTOP"),
            ),
            additional_machine_smoke=AdditionalMachineSmokePolicy(
                allowed=True,
                mandatory=False,
            ),
        ),
    )
    policy.validate()
    return policy
