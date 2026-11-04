"""Reusable modal wizard: guarded navigation and externally owned state."""
import pytest


def test_next_is_guarded_and_cancel_has_a_callback():
    from emtk.wizard import Wizard, WizardStep
    calls=[]
    wizard=Wizard('Setup',[WizardStep('one','First',can_next=lambda:(False,'Check the filter.')),
                            WizardStep('two','Second')],on_cancel=lambda:calls.append('cancel'))
    assert not wizard.next()
    assert wizard.index==0 and wizard.message=='Check the filter.'
    wizard.show();wizard.cancel()
    assert calls==['cancel'] and not wizard.window.open


def test_external_index_is_authoritative_and_steps_cannot_be_skipped():
    from emtk.wizard import Wizard, WizardStep
    state={'index':0,'ready':False}
    def advance():
        if not state['ready']:return False
        state['index']+=1
        return True
    wizard=Wizard('Setup',[WizardStep('one','First'),WizardStep('two','Second')],
                  index_source=lambda:state['index'],on_next=advance,allow_back=False)
    assert not wizard.next() and wizard.index==0
    state['ready']=True
    assert wizard.next() and wizard.index==1
    assert not wizard.back()
    assert not wizard.next(), 'last step cannot run a next callback past the end'


def test_shared_widget_renders_and_real_next_click_advances():
    import emtk
    from emtk.app import ImApp
    from emtk.testing import RecordingPainter
    from emtk.wizard import Wizard,WizardStep
    wizard=Wizard('Setup',[WizardStep('one','First','Insert water.'),WizardStep('two','Second','Insert buffer.')])
    wizard.show()
    app=ImApp(lambda:wizard.draw((0,0,800,600)))
    p=RecordingPainter();app.draw(p,0,0,800,600)
    assert 'Insert water.' in p.strings
    x,y,w,h=wizard.rects['wizard_next']
    app.press(x+w/2,y+h/2);app.draw(RecordingPainter(),0,0,800,600)
    app.release();p=RecordingPainter();app.draw(p,0,0,800,600)
    assert wizard.index==1
    assert 'Insert buffer.' in p.strings


def test_duplicate_step_keys_are_refused():
    from emtk.wizard import Wizard,WizardStep
    with pytest.raises(ValueError):
        Wizard('Setup',[WizardStep('one','First'),WizardStep('one','Other')])
