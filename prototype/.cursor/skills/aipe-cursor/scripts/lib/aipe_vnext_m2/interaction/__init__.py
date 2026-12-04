"""B1 internal adapters. Intent and presentation values are never capabilities."""
from .grammar import CanonicalRequest, grammar_identity, production_route, validation_route
from .routing import resolve_intent
from .bootstrap import detect_bootstrap, complete_bootstrap, initialize_bootstrap

__all__ = ['CanonicalRequest', 'grammar_identity', 'production_route',
           'validation_route', 'resolve_intent', 'detect_bootstrap',
           'complete_bootstrap', 'initialize_bootstrap']
