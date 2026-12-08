"""Exceções de domínio. Mensagens são em português e apresentáveis ao usuário."""
from __future__ import annotations


class DomainError(Exception):
    """Base de todos os erros de regra de negócio."""


class ValidationError(DomainError):
    pass


class NotFoundError(DomainError):
    pass


class BusinessRuleError(DomainError):
    pass


class ImmutableError(BusinessRuleError):
    """Tentativa de alterar algo que, por regra, é imutável."""


class ActiveSessionExistsError(BusinessRuleError):
    pass


class NoActiveSessionError(BusinessRuleError):
    pass


class InvalidSessionStateError(BusinessRuleError):
    pass


class MandatoryObjectiveActiveError(BusinessRuleError):
    """Há um objetivo obrigatório pendente: criação de novos objetivos bloqueada."""


class WeightsSumError(BusinessRuleError):
    pass


class FolderNotEmptyError(BusinessRuleError):
    pass


class EvaluationNotAvailableError(BusinessRuleError):
    pass


class BackupError(DomainError):
    pass
