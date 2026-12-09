"""Tests for parameter declarations via class variables and add_param."""

from matr1x.core.system import Parameter, System


class Declared(System):
    """System declaring its parameter in the class body."""

    my_param = Parameter("dev p1", "cnt", getter=lambda: 1.0)


class Legacy(System):
    """System adding its parameters imperatively."""

    def __init__(self, tag: str = "a"):
        """Initialize the system and add one tagged parameter."""
        super().__init__()
        self.add_param(f"{tag} p1", "cnt", getter=lambda: 1.0)


def test_class_body_parameter_declaration():
    """Class-declared parameters appear in the parameter list."""
    system = Declared()
    assert system.parameters == [Declared.my_param]
    assert system.columns == ["dev p1"]


def test_add_param_is_instance_level():
    """Parameters added via add_param stay isolated per instance."""
    first = Legacy("a")
    second = Legacy("b")
    assert first.columns == ["a p1"]
    assert second.columns == ["b p1"]


def test_clear_parameters_removes_imperative_parameters():
    """clear_parameters removes the imperatively added parameters."""
    system = Legacy()
    assert system.columns == ["a p1"]
    system.clear_parameters()
    assert system.parameters == []


def test_declared_parameters_come_first():
    """Class-declared parameters precede the imperatively added ones."""

    class Mixed(System):
        """System mixing both declaration styles."""

        base = Parameter("a p1", "cnt", getter=lambda: 1.0)

        def __init__(self):
            """Initialize the system and add one more parameter."""
            super().__init__()
            self.add_param("b p1", "cnt", getter=lambda: 1.0)

    system = Mixed()
    assert system.columns == ["a p1", "b p1"]
