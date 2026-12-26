"""Areas of the Karkas Desk API (plan К1).

Each module adds its routes with `register(app, deps)`; `AREAS` is the order they are
registered in, which is the order FastAPI matches them (the SPA fallback comes last,
in `app.create_app`).
"""

from karkas_ai.routes import (
    ai_desk,
    design,
    gates,
    issues,
    model_views,
    notifications,
    ops,
    packages,
    plot_objects,
    releases,
    source,
    start,
    tasks,
    team,
    work_files,
    workspace,
)

AREAS = (
    ops,
    source,
    work_files,
    plot_objects,
    releases,
    start,
    workspace,
    model_views,
    packages,
    issues,
    team,
    gates,
    tasks,
    notifications,
    ai_desk,
    design,
)
