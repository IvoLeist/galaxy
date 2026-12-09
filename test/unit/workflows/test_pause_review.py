from unittest.mock import Mock

import pytest

from galaxy import model
from galaxy.app_unittest_utils import galaxy_mock
from galaxy.exceptions import Conflict
from galaxy.managers.hdas import HDAManager
from galaxy.schema.fields import Security
from galaxy.schema.invocation import InvocationUpdatePayload
from galaxy.webapps.galaxy.services.invocations import InvocationsService
from galaxy.workflow.modules import PauseModule
from galaxy.workflow.run import WorkflowProgress
from .workflow_support import (
    MockApp,
    yaml_to_model,
)


@pytest.mark.parametrize("outcome", ["success", "failed_upload", "concurrent_rejection"])
def test_review_waits_for_exact_upload_and_recovers_after_reload(monkeypatch, outcome):
    app = MockApp()
    app.config.admin_users_list = []
    trans = galaxy_mock.MockTrans(app=app)
    trans.init_user_in_database()
    trans.user_is_admin = False
    monkeypatch.setattr(Security, "security", trans.security, raising=False)
    history = model.History(user=trans.user)
    session = trans.sa_session
    session.add(history)
    session.commit()
    workflow = yaml_to_model("""
steps:
  - type: data_input
  - type: pause
    inputs:
      input:
        connections:
          - "@output_step": 0
            output_name: output
    workflow_outputs:
      - output_name: output
        label: corrected
""")
    invocation = model.WorkflowInvocation(history=history, workflow=workflow, state="ready")
    source, pause = [
        model.WorkflowInvocationStep(workflow_step=step, workflow_invocation=invocation, state=state)
        for step, state in zip(workflow.steps, ("scheduled", "ready"))
    ]
    session.add_all([source, pause])
    session.commit()
    app.hda_manager = app[HDAManager]
    original = app.hda_manager.create(history=history, extension="txt", name="alignment")
    original.state = "ok"
    source.add_output("output", original)
    upload = app.hda_manager.create(history=history, extension="txt")
    upload.state = "queued"
    session.commit()
    tools = Mock()
    tools.create_fetch.return_value = {"outputs": [{"id": trans.security.encode_id(upload.id)}]}
    service = InvocationsService(trans.security, Mock(), app.workflow_manager, tools, Mock(), Mock())
    assert service.show_invocation_step(trans, pause.id)["review_input"] == {"id": original.id, "src": "hda"}
    payload = InvocationUpdatePayload(action=True, reviewed_content="corrected transcript")
    if outcome == "concurrent_rejection":

        def reject_while_uploading(*_):
            service.update_invocation_step(trans, invocation.id, pause.id, InvocationUpdatePayload(action=False))
            return {"outputs": [{"id": trans.security.encode_id(upload.id)}]}

        tools.create_fetch.side_effect = reject_while_uploading
        with pytest.raises(Conflict):
            service.update_invocation_step(trans, invocation.id, pause.id, payload)
        assert pause.action is False
        assert not pause.output_datasets
        assert upload.deleted
        return

    upload_succeeded = outcome == "success"
    service.update_invocation_step(trans, invocation.id, pause.id, payload)
    fetch = tools.create_fetch.call_args.args[1]
    assert fetch.history_id == history.id
    element = fetch.targets[0].elements[0]
    assert (element.src, element.paste_content, element.ext) == ("pasted", payload.reviewed_content, original.extension)
    with pytest.raises(Conflict):
        service.update_invocation_step(trans, invocation.id, pause.id, payload)
    tools.create_fetch.assert_called_once()

    module = PauseModule(trans)
    progress = WorkflowProgress(invocation, {}, Mock(), {})
    assert module.execute(trans, progress, pause) is False
    assert not progress.outputs
    upload.state = "ok" if upload_succeeded else "error"
    session.commit()
    assert module.execute(trans, progress, pause) is upload_succeeded
    session.commit()
    if upload_succeeded:
        assert invocation.get_output_object("corrected") == upload
        module.recover_mapping(pause, progress)
        assert progress.outputs[pause.workflow_step_id] == {"output": upload}
        assert len(pause.output_datasets) == len(invocation.output_datasets) == 1
    else:
        assert pause.action is None
        assert not pause.output_datasets
        assert not invocation.output_datasets
        assert service.show_invocation_step(trans, pause.id)["review_input"]["id"] == original.id
