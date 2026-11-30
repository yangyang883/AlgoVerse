"""D10 有证据的结果解释（AV-M1-D10）。

只引用执行器真实返回的 input/output/metrics/validation/run_id；
不调用模型补全数字，不推断比较次数，不把本机计时当作跨平台基准。
"""
from __future__ import annotations

import platform
import time
from dataclasses import dataclass
from typing import Any

from app.schemas.models import ExperimentResult, ReportResult

EVIDENCE_FIELDS = (
    "run_id",
    "config.algorithm",
    "input",
    "output",
    "metrics",
    "validation",
    "trace_truncated",
)


@dataclass(frozen=True)
class Explanation:
    run_id: str
    algorithm: str
    input_size: int
    output_summary: str
    observed_metrics: dict[str, Any]
    validation: dict[str, Any]
    evidence_fields: tuple[str, ...]
    uncertainties: list[str]
    timing_environment: dict[str, str]

    def text(self) -> str:
        metrics = "、".join(f"{k}={v}" for k, v in self.observed_metrics.items())
        metrics = metrics or "执行器未提供指标"
        reason = self.validation.get("reason")
        validation = f"valid={self.validation.get('valid')}"
        if reason:
            validation += f"（{reason}）"
        env = "、".join(f"{k}={v}" for k, v in self.timing_environment.items())
        return "\n".join([
            f"run_id={self.run_id} 使用 {self.algorithm} 处理 {self.input_size} 项输入。",
            f"执行器输出：{self.output_summary}。",
            f"执行器上报指标：{metrics}。",
            f"结果校验：{validation}。",
            f"不确定性：{'；'.join(self.uncertainties)}",
            f"计时环境：{env}。",
        ])

    def to_report(self, run: ExperimentResult) -> ReportResult:
        return ReportResult(run=run, explanation=self.text(), limitations=list(self.uncertainties))


def _output_summary(output: list[int]) -> str:
    if not output:
        return "空数组"
    head = "、".join(str(value) for value in output[:10])
    if len(output) > 10:
        return f"[{head}…] 共 {len(output)} 项"
    return f"[{head}] 共 {len(output)} 项"


def _default_environment() -> dict[str, str]:
    clock = time.get_clock_info("perf_counter")
    return {
        "python": platform.python_version(),
        "platform": platform.system(),
        "machine": platform.machine(),
        "perf_counter_monotonic": str(clock.monotonic),
        "perf_counter_resolution": f"{clock.resolution:.9g}s",
    }


def build_explanation(
    result: ExperimentResult,
    *,
    environment: dict[str, str] | None = None,
) -> Explanation:
    """从真实执行结果构造解释；缺失指标不补数，不写模型臆测值。"""
    metrics = {
        key: value
        for key, value in result.metrics.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    uncertainties = [
        "指标只引用执行器上报字段，未由模型推断比较次数或耗时。",
    ]
    if "elapsed_ms" in metrics:
        uncertainties.append(
            "elapsed_ms 仅计本机 perf_counter 的核心排序循环，环境变化时不作横向基准。"
        )
    if result.trace_truncated:
        uncertainties.append("轨迹已截断，缺失步骤不能用于逐步动画或计数推断。")
    if result.validation.reason:
        uncertainties.append(f"验证提示：{result.validation.reason}")

    return Explanation(
        run_id=result.run_id,
        algorithm=str(result.config.algorithm),
        input_size=len(result.input),
        output_summary=_output_summary(result.output),
        observed_metrics=metrics,
        validation={"valid": result.validation.valid, "reason": result.validation.reason},
        evidence_fields=EVIDENCE_FIELDS,
        uncertainties=uncertainties,
        timing_environment=dict(environment or _default_environment()),
    )
