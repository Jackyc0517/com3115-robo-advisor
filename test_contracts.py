"""Contracts must fail explicitly until each owner implements them."""
import importlib
import pytest


@pytest.mark.parametrize('module,function,args', [
    ('risk', 'score_risk', ({},)),
    ('optimizer', 'optimize_portfolio', (None, {})),
])
def test_pending_module_cannot_return_fake_results(module, function, args):
    from importlib.util import find_spec
    assert find_spec(module) is not None, f'Missing shared module: {module}'
    with pytest.raises(NotImplementedError, match='not implemented'):
        getattr(importlib.import_module(module), function)(*args)
