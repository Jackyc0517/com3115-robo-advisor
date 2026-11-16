"""Offline scaffold checks: python -m pytest -q"""
from pathlib import Path
from streamlit.testing.v1 import AppTest


def test_scaffold_opens_and_does_not_claim_financial_results():
    path = Path(__file__).with_name('app.py')
    assert path.exists(), 'The shared app has not been implemented yet'
    app = AppTest.from_file(str(path)).run()
    assert not app.exception
    assert app.title[0].value == 'COM3115 Robo-Advisor'
    assert any('not implemented' in item.value for item in app.warning)
    assert app.button[0].disabled
