"""Helpers that other web test files import, moved here from the test file that first defined them."""



def row(name, model, effort, alias=None):
    return {"name": name, "pid": 1, "sessionId": name, "scope": "example", "project": "projects/x", "projectTitle": "x",
            "role": "front", "status": "idle", "lane": "subscription-1", "model": model, "effort": effort,
            "modelSource": "alias" if alias else ("launch" if model else None),
            "effortSource": "launch" if effort else None, "modelAlias": alias}
