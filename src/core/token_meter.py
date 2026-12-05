# src/core/token_meter.py
from __future__ import annotations


class BudgetExceededError(Exception):
    """Raised when a model call would exceed the per-task token budget."""

    def __init__(
        self,
        reason: str,
        detail: str,
        used: int,
        limit: int,
    ) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.used = used
        self.limit = limit


class TokenMeter:
    def __init__(self, per_task_limit: int) -> None:
        if per_task_limit <= 0:
            raise ValueError("per_task_limit must be positive")

        self.per_task_limit = per_task_limit
        self.used = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0

        # 预扣状态
        self._reserved_prompt_tokens = 0
        self._reserved_completion_tokens = 0

    @property
    def remaining(self) -> int:
        return max(self.per_task_limit - self.used, 0)

    @property
    def usage_ratio(self) -> float:
        if self.per_task_limit == 0:
            return 0.0
        return self.used / self.per_task_limit

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """
        保守估算：
        - 中文按字符数计
        - 非中文按 4 字符 ≈ 1 token
        """
        if not text:
            return 0

        cjk_chars = sum(
            1
            for ch in text
            if "\u4e00" <= ch <= "\u9fff"
            or "\u3400" <= ch <= "\u4dbf"
            or "\uf900" <= ch <= "\ufaff"
        )
        other_chars = len(text) - cjk_chars

        return cjk_chars + (other_chars + 3) // 4

    def reserve(self, prompt_text: str, max_output_tokens: int) -> None:
        if max_output_tokens < 0:
            raise ValueError("max_output_tokens must be non-negative")

        est_prompt = self.estimate_tokens(prompt_text)
        projected = self.used + est_prompt + max_output_tokens

        if projected > self.per_task_limit:
            raise BudgetExceededError(
                reason="per_task_limit_exceeded",
                detail=(
                    f"reserve would exceed limit: "
                    f"used={self.used}, est_prompt={est_prompt}, "
                    f"max_output={max_output_tokens}, limit={self.per_task_limit}"
                ),
                used=self.used,
                limit=self.per_task_limit,
            )

        # 乐观预扣
        self._reserved_prompt_tokens = est_prompt
        self._reserved_completion_tokens = max_output_tokens
        self.used += est_prompt + max_output_tokens

    def commit(self, prompt_tokens: int, completion_tokens: int) -> None:
        if prompt_tokens < 0 or completion_tokens < 0:
            raise ValueError("token counts must be non-negative")

        # 先算"撤销预扣后的已用"，超限时不改状态，避免预扣被吞掉。
        base = self.used - self._reserved_prompt_tokens - self._reserved_completion_tokens
        actual = prompt_tokens + completion_tokens
        if base + actual > self.per_task_limit:
            raise BudgetExceededError(
                reason="actual_usage_exceeded",
                detail=(
                    f"commit exceeds limit: "
                    f"used_before={base}, actual={actual}, "
                    f"limit={self.per_task_limit}"
                ),
                used=base,
                limit=self.per_task_limit,
            )

        self.used = base + actual
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        self.calls += 1

        self._reserved_prompt_tokens = 0
        self._reserved_completion_tokens = 0

    def commit_estimate(self, max_output_tokens: int) -> None:
        """
        模型失败时调用：
        按预扣的 prompt 估算 + 给定的 max_output_tokens 结算
        """
        if max_output_tokens < 0:
            raise ValueError("max_output_tokens must be non-negative")

        self.used += max_output_tokens - self._reserved_completion_tokens

        self.prompt_tokens += self._reserved_prompt_tokens
        self.completion_tokens += max_output_tokens
        self.calls += 1

        self._reserved_prompt_tokens = 0
        self._reserved_completion_tokens = 0

    def reset(self) -> None:
        self.used = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0
        self._reserved_prompt_tokens = 0
        self._reserved_completion_tokens = 0
