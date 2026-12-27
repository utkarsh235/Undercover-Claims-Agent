from backend.main import app


def resolve(schema, components):
    ref = schema.get("$ref")
    return components[ref.split("/")[-1]] if ref else schema


def operations():
    spec = app.openapi()
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            yield f"{method.upper()} {path}", operation, spec


def test_every_operation_has_an_id_and_a_one_line_docstring():
    for name, operation, _ in operations():
        assert operation.get("operationId"), name
        assert operation.get("description"), name
        assert "\n" not in operation["description"], name


def test_every_input_is_required():
    for name, operation, spec in operations():
        for parameter in operation.get("parameters", []):
            assert parameter["required"], f"{name} {parameter['name']}"
        body = operation.get("requestBody")
        if body:
            assert body["required"], name
            schema = resolve(
                body["content"]["application/json"]["schema"],
                spec["components"]["schemas"],
            )
            assert set(schema.get("required", [])) == set(schema["properties"]), name
