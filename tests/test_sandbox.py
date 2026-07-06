from sandbox.manager import resolve_path, instance_image_name


def test_resolve_path_leaves_absolute_paths_untouched():
    assert resolve_path("/testbed/foo/bar.py", "/testbed") == "/testbed/foo/bar.py"


def test_resolve_path_joins_relative_paths_against_repo_path():
    assert resolve_path("foo/bar.py", "/testbed") == "/testbed/foo/bar.py"


def test_resolve_path_handles_bare_filename():
    assert resolve_path("setup.py", "/testbed") == "/testbed/setup.py"


def test_instance_image_name_matches_swebench_convention():
    # mirrors swebench.harness.test_spec.TestSpec.instance_image_key: lowercase
    # instance_id, "__" replaced with "_1776_", under the "swebench" namespace.
    assert (
        instance_image_name("django__django-11099")
        == "swebench/sweb.eval.x86_64.django_1776_django-11099:latest"
    )
