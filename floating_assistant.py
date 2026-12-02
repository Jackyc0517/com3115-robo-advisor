"""Mount the floating selection and chat controls in the dashboard document."""
from dashboard_components import local_component


def render_assistant(data, on_submit, on_configure, on_workbench):
    """Mount the persistent workbench shared by all three dashboard tabs."""
    component = local_component("portfolio_desk_assistant", "assistant_component", "assistant",
                                scripts_before=("vendor/html2canvas-1.4.1.min.js", "vendor/markdown-it-14.1.1.min.js",
                                                "vendor/echarts-common-5.6.0.min.js", "selection_preview.js",
                                                "workbench_answer.js", "workbench_selection.js", "workbench_resize.js"),
                                styles_after=("workbench_answer.css", "workbench_selection.css", "workbench_resize.css",
                                              "workbench_motion.css"))
    return component(data=data, key="desk_assistant", on_submit_change=on_submit, on_configure_change=on_configure,
                     on_workbench_change=on_workbench, isolate_styles=False, height="content")
