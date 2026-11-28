from ..config.settings import SandboxConfig, get_config
from ..schemas.financial import CodeExecInput, CodeExecResult
from .execute_local import LocalSandboxExecutor


class CodeExecutor:
    """Execute Python in sandbox with limits."""

    def __init__(self, config: SandboxConfig | None = None):
        self.config = config or get_config().sandbox
        self._impl = LocalSandboxExecutor(self.config)

    async def execute_python(
        self,
        code: str,
        inputs: list[CodeExecInput] | None = None,
    ) -> CodeExecResult:
        return await self._impl.execute_python(code, inputs)
