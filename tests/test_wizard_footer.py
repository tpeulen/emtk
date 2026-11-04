import emtk
from emtk.app import ImApp
from emtk.testing import RecordingPainter
from emtk.wizard import Wizard, WizardStep


def test_navigation_stays_at_bottom_below_scrollable_long_body():
    wiz = Wizard('Long wizard', [WizardStep('one','First'), WizardStep('two','Second')])
    wiz.show()
    def body(step):
        for i in range(100):
            emtk.im.text('Long instruction line ' + str(i))
    app = ImApp(lambda: wiz.draw((0,0,800,600), body))
    app.draw(RecordingPainter(),0,0,800,600)
    bx,by,bw,bh=wiz.window.box
    px,py,pw,ph=wiz.rects['wizard_back']
    nx,ny,nw,nh=wiz.rects['wizard_next']
    assert by+bh-65 <= ny and ny+nh <= by+bh
    assert py == ny and nx > px+pw, 'Previous left, Next right on a stable footer'
    app.press(nx+nw/2,ny+nh/2);app.draw(RecordingPainter(),0,0,800,600)
    app.release();app.draw(RecordingPainter(),0,0,800,600)
    assert wiz.index == 1, 'long scrolling content must not intercept footer clicks'


def test_external_workflow_can_implement_guarded_previous():
    state={'index':1,'safe':False}
    def back():
        if not state['safe']:return False
        state['index']-=1
        return True
    wiz=Wizard('Domain',[WizardStep('a','A'),WizardStep('b','B')],
               index_source=lambda:state['index'],on_back=back,
               can_back=lambda:state['safe'])
    assert not wiz.back() and wiz.index==1
    state['safe']=True
    assert wiz.back() and wiz.index==0
