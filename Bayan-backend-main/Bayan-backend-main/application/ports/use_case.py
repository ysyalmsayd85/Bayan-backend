"""Use-case protocol — unify the call contract.

application/ports/use_case.py
─────────────────────────────────────────────────────────

All application use-cases share a single callable contract
(``__call__``) returning a ``Result``.  This protocol lets
wiring / DI code depend on the abstract shape rather than
any concrete use-case class.

Example
-------
.. code-block:: python

    from application.ports.use_case import UseCase

    class RequestBookUseCase(UseCase[RequestBookInput, RequestBookOutput]):
        async def __call__(self, input_dto: RequestBookInput) -> Result[RequestBookOutput, AppError]:
            ...
"""

from __future__ import annotations

import abc
from typing import Generic, TypeVar

from shared.result import Result

I = TypeVar("I")  # noqa: E741
O = TypeVar("O")  # noqa: E741


class UseCase(abc.ABC, Generic[I, O]):
    """Abstract base for all application use-cases.

    Subclasses must implement ``__call__`` (not ``execute``).
    The unified ``__call__`` contract gives DI / middleware a
    single way to invoke any use-case.
    """

    @abc.abstractmethod
    async def __call__(self, input_dto: I) -> Result[O, object]:
        """Execute the use-case against *input_dto*."""
        raise NotImplementedError
