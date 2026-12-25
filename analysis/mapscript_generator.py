from __future__ import annotations

import re
import xml.etree.ElementTree as ET


class MapScriptGenerationError(ValueError):
    pass


TYPE_ALIASES = {
    **{name: "string" for name in (
        "anygamelink", "gamelink", "filepath", "actormsg", "aidef", "modelanim",
        "attributegame", "attributeplayer", "attributevalue", "catalogentry",
        "catalogfieldname", "catalogfieldpath", "reference", "catalogscope", "charge",
        "convcharacter", "convline", "convstateindex", "conversationtag", "cooldown",
        "fontstyle", "gameoption", "gameoptionvalue", "modelcamera", "timeofday",
        "layoutframe", "layoutframerel", "userfield", "userinstance", "water")},
    **{name: "int" for name in (
        "aidefwave", "cinematic", "conversation", "reply", "datatable", "dialog",
        "control", "difficulty", "objective", "path", "ping", "planet", "playercolor",
        "portrait", "transmission")},
    "animlengthquery": "generichandle",
    "targetfilter": "unitfilter",
}


def trigger_symbol(name: str) -> str:
    symbol = "gt_" + re.sub(r"[^0-9A-Za-z_]", "", name)
    if not symbol[3:]:
        raise MapScriptGenerationError(f"触发器名无法生成 Galaxy 符号: {name!r}")
    return symbol


def variable_symbol(name: str, prefix: str) -> str:
    symbol = prefix + re.sub(r"[^0-9A-Za-z_]", "", name)
    if not symbol[len(prefix):]:
        raise MapScriptGenerationError(f"变量名无法生成 Galaxy 符号: {name!r}")
    return symbol


def _quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("\r", "\\r").replace("\n", "\\n")
    return f'"{escaped}"'


def _literal_value(text: str, kind: str, parameter_id: str | None) -> str:
    if kind in ("int", "fixed", "float"):
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", text):
            raise MapScriptGenerationError(
                f"参数 {parameter_id} 不是合法 {kind} 字面量: {text!r}")
        return text
    if kind == "bool":
        if text not in ("true", "false"):
            raise MapScriptGenerationError(
                f"参数 {parameter_id} 不是合法 bool 字面量: {text!r}")
        return text
    if kind in ("string", "text"):
        return _quote(text)
    raise MapScriptGenerationError(
        f"暂不支持参数类型 {kind!r}: {parameter_id}")


def _parameter_value(parameter: ET.Element, trigger_symbols: dict[str, str],
                     expected_type: str | None = None, *, depth: int = 0,
                     render_call=None, elements: dict[str, ET.Element] | None = None,
                     function_specs: dict[str, dict] | None = None,
                     variable_symbols: dict[str, str] | None = None,
                     variable_types: dict[str, str] | None = None,
                     parameter_symbols: dict[str, str] | None = None,
                     parameter_types: dict[str, str] | None = None,
                     preset_values: dict[tuple[str, str], dict] | None = None,
                     return_type: str | None = None) -> str:
    expression = parameter.find("FunctionCall")
    if expression is not None:
        if render_call is None or elements is None:
            raise MapScriptGenerationError("Param FunctionCall 表达式缺少渲染上下文")
        call_id = expression.get("Id")
        rendered = render_call(call_id, depth=depth + 1, as_expression=True,
                               return_type=return_type)
        if expected_type is not None:
            call = elements.get(call_id)
            definition = call.find("FunctionDef") if call is not None else None
            key = (f"{definition.get('Library') or ''}:{definition.get('Id')}"
                   if definition is not None else "")
            spec = (function_specs or {}).get(key)
            if spec is None:
                raise MapScriptGenerationError(
                    f"Param 表达式缺少返回类型信息: {call_id}")
            if spec.get("return_type") != expected_type:
                raise MapScriptGenerationError(
                    f"Param 表达式返回类型 {spec.get('return_type')!r} "
                    f"与参数类型 {expected_type!r} 不符")
        return rendered
    value_element = parameter.find("ValueElement")
    if value_element is not None:
        if value_element.get("Type") != "Trigger":
            raise MapScriptGenerationError(
                f"暂不支持 ValueElement 类型: {value_element.get('Type')}")
        referenced = value_element.get("Id")
        if referenced not in trigger_symbols:
            raise MapScriptGenerationError(f"触发器引用缺失: {referenced}")
        if expected_type is not None and expected_type != "trigger":
            raise MapScriptGenerationError(
                f"触发器引用不能用于参数类型 {expected_type}")
        return trigger_symbols[referenced]
    preset = parameter.find("Preset")
    if preset is not None:
        if preset.get("Type") != "PresetValue":
            raise MapScriptGenerationError(
                f"暂不支持 Preset 引用类型: {preset.get('Type')}")
        key = (preset.get("Library") or "", preset.get("Id"))
        spec = (preset_values or {}).get(key)
        if spec is None:
            raise MapScriptGenerationError(f"PresetValue 引用缺失: {key}")
        base_type = TYPE_ALIASES.get(spec.get("base_type"), spec.get("base_type"))
        if expected_type is not None and base_type != expected_type:
            raise MapScriptGenerationError(
                f"PresetValue {key} BaseType {base_type!r} 与参数类型 {expected_type!r} 不符")
        value = spec.get("value")
        if value is None:
            raise MapScriptGenerationError(f"PresetValue 缺少 Value: {key}")
        if value == "null":
            return "null"
        return _literal_value(value, base_type, parameter.get("Id"))
    parameter_ref = parameter.find("Parameter")
    if parameter_ref is not None:
        if parameter_ref.get("Type") != "ParamDef":
            raise MapScriptGenerationError(
                f"暂不支持 Parameter 引用类型: {parameter_ref.get('Type')}")
        parameter_id = parameter_ref.get("Id")
        symbol = (parameter_symbols or {}).get(parameter_id)
        if symbol is None:
            raise MapScriptGenerationError(f"Parameter 引用缺失或越界: {parameter_id}")
        actual_type = (parameter_types or {}).get(parameter_id)
        if expected_type is not None and actual_type != expected_type:
            raise MapScriptGenerationError(
                f"Parameter {parameter_id} 类型 {actual_type!r} 与参数类型 {expected_type!r} 不符")
        return symbol
    variable = parameter.find("Variable")
    if variable is not None:
        variable_id = variable.get("Id")
        symbol = (variable_symbols or {}).get(variable_id)
        if symbol is None:
            raise MapScriptGenerationError(f"Variable 引用缺失或未声明: {variable_id}")
        actual_type = (variable_types or {}).get(variable_id)
        if expected_type is not None and actual_type != expected_type:
            raise MapScriptGenerationError(
                f"Variable {variable_id} 类型 {actual_type!r} 与参数类型 {expected_type!r} 不符")
        return symbol
    value_id = parameter.find("ValueId")
    if value_id is not None:
        referenced = value_id.get("Id")
        if referenced not in trigger_symbols:
            raise MapScriptGenerationError(
                f"暂不支持 ValueId 引用非触发器元素: {referenced}")
        if expected_type is not None and expected_type != "trigger":
            raise MapScriptGenerationError(
                f"触发器 ValueId 不能用于参数类型 {expected_type}")
        return trigger_symbols[referenced]
    value = parameter.find("Value")
    value_type = parameter.find("ValueType")
    if value is None or value_type is None:
        raise MapScriptGenerationError(
            f"参数 {parameter.get('Id')} 缺少 Value 或 ValueType")
    text = value.text or ""
    kind = TYPE_ALIASES.get(value_type.get("Type"), value_type.get("Type"))
    if expected_type is not None and kind != expected_type:
        raise MapScriptGenerationError(
            f"参数 {parameter.get('Id')} 类型 {kind!r} 与函数签名 {expected_type!r} 不符")
    return _literal_value(text, kind, parameter.get("Id"))


def generate_mapscript(trigger_data: bytes, trigger_strings: bytes, *,
                       function_names: dict[str, str],
                       function_specs: dict[str, dict] | None = None,
                       preset_values: dict[tuple[str, str], dict] | None = None,
                       map_name: str = "Just Another StarCraft II Map",
                       library_inits: dict[str, str] | None = None,
                       library_includes: dict[str, str] | None = None) -> bytes:
    if "\r" in map_name or "\n" in map_name:
        raise MapScriptGenerationError("map_name 不能包含换行")
    root = ET.fromstring(trigger_data)
    if root.tag != "TriggerData":
        raise MapScriptGenerationError("TriggerData 根元素无效")
    root_items = root.findall("Root")
    if len(root_items) != 1:
        raise MapScriptGenerationError("TriggerData 必须恰好包含一个 Root")
    names = {}
    for line in trigger_strings.decode("utf-8-sig", "replace").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            names[key] = value
    elements = {}
    for element in root.findall("Element"):
        element_id = element.get("Id")
        if not element_id or element_id in elements:
            raise MapScriptGenerationError(f"TriggerData 元素 ID 缺失或重复: {element_id}")
        elements[element_id] = element
    preset_values = dict(preset_values or {})
    for preset in root.findall("Element"):
        if preset.get("Type") != "Preset":
            continue
        base_type = preset.find("BaseType")
        if base_type is None:
            raise MapScriptGenerationError(f"Preset 缺少 BaseType: {preset.get('Id')}")
        for item in preset.findall("Item"):
            if item.get("Type") != "PresetValue":
                continue
            value_id = item.get("Id")
            value_element = elements.get(value_id)
            if value_element is None or value_element.get("Type") != "PresetValue":
                raise MapScriptGenerationError(f"PresetValue 缺失: {value_id}")
            preset_values[("", value_id)] = {
                "owner_id": preset.get("Id"),
                "owner_name": preset.findtext("Identifier"),
                "name": value_element.findtext("Identifier"),
                "value": value_element.findtext("Value"),
                "base_type": base_type.get("Value"),
            }
    variable_types = {}
    variable_initializers = {}
    for element in root.findall("Element"):
        if element.get("Type") != "Variable":
            continue
        variable_id = element.get("Id")
        variable_type = element.find("VariableType")
        if variable_type is None or variable_type.find("Constant") is not None:
            raise MapScriptGenerationError(f"暂不支持常量 Variable: {variable_id}")
        if variable_type.find("ArraySize") is not None or element.find("Array") is not None:
            raise MapScriptGenerationError(f"暂不支持数组 Variable: {variable_id}")
        type_element = variable_type.find("Type")
        if type_element is None:
            raise MapScriptGenerationError(f"Variable 缺少类型: {variable_id}")
        variable_types[variable_id] = TYPE_ALIASES.get(
            type_element.get("Value"), type_element.get("Value"))
        initializer = element.find("Value[@Type='Param']")
        if initializer is not None:
            variable_initializers[variable_id] = initializer.get("Id")
    triggers = []
    global_variable_ids = []
    custom_function_ids = []
    for item in root_items[0].findall("Item"):
        if item.get("Type") == "Variable":
            global_variable_ids.append(item.get("Id"))
            continue
        if item.get("Type") == "FunctionDef":
            custom_function_ids.append(item.get("Id"))
            continue
        if item.get("Type") != "Trigger":
            raise MapScriptGenerationError(
                f"暂不支持 Root 元素类型: {item.get('Type')}")
        trigger_id = item.get("Id")
        element = elements.get(trigger_id)
        if element is None or element.get("Type") != "Trigger":
            raise MapScriptGenerationError(f"Trigger 元素缺失: {trigger_id}")
        name = names.get(f"Trigger/Name/{trigger_id}")
        if not name:
            raise MapScriptGenerationError(f"触发器缺少名称: {trigger_id}")
        triggers.append((trigger_id, name, trigger_symbol(name), element))
    trigger_symbols = {trigger_id: symbol for trigger_id, _, symbol, _ in triggers}
    variable_symbols = {}
    trigger_locals = {}
    for variable_id in global_variable_ids:
        if variable_id not in variable_types:
            raise MapScriptGenerationError(f"全局 Variable 缺失: {variable_id}")
        name = names.get(f"Variable/Name/{variable_id}")
        if not name:
            raise MapScriptGenerationError(f"全局 Variable 缺少名称: {variable_id}")
        symbol = variable_symbol(name, "gv_")
        if symbol in variable_symbols.values():
            raise MapScriptGenerationError(f"Variable 符号重复: {symbol}")
        variable_symbols[variable_id] = symbol
    for trigger_id, _, _, trigger in triggers:
        locals_for_trigger = []
        for ref in trigger.findall("Variable"):
            variable_id = ref.get("Id")
            if variable_id not in variable_types:
                raise MapScriptGenerationError(f"局部 Variable 缺失: {variable_id}")
            if variable_id in variable_symbols:
                raise MapScriptGenerationError(f"Variable 被重复声明或共享: {variable_id}")
            name = names.get(f"Variable/Name/{variable_id}")
            if not name:
                raise MapScriptGenerationError(f"局部 Variable 缺少名称: {variable_id}")
            symbol = variable_symbol(name, "lv_")
            if symbol in variable_symbols.values():
                raise MapScriptGenerationError(f"Variable 符号重复: {symbol}")
            variable_symbols[variable_id] = symbol
            locals_for_trigger.append(variable_id)
        trigger_locals[trigger_id] = locals_for_trigger
    function_names = dict(function_names)
    function_specs = dict(function_specs or {})
    parameter_symbols = {}
    parameter_types = {}
    custom_functions = []
    custom_symbols = set()
    for function_id in custom_function_ids:
        element = elements.get(function_id)
        if element is None or element.get("Type") != "FunctionDef":
            raise MapScriptGenerationError(f"FunctionDef 缺失: {function_id}")
        if element.find("ScriptCode") is not None or element.find("SubFunctionType") is not None:
            raise MapScriptGenerationError(
                f"暂不支持 ScriptCode/SubFunctions FunctionDef: {function_id}")
        return_type = "void"
        return_element = element.find("ReturnType")
        if return_element is not None:
            type_element = return_element.find("Type")
            if type_element is None:
                raise MapScriptGenerationError(f"FunctionDef 缺少返回类型: {function_id}")
            return_type = TYPE_ALIASES.get(type_element.get("Value"), type_element.get("Value"))
            if return_type not in ("int", "fixed", "float", "bool", "string", "text"):
                raise MapScriptGenerationError(
                    f"暂不支持 FunctionDef 返回类型: {return_type}")
        name = element.findtext("Identifier") or names.get(f"FunctionDef/Name/{function_id}")
        if not name:
            raise MapScriptGenerationError(f"FunctionDef 缺少名称: {function_id}")
        symbol = "gf_" + re.sub(r"[^0-9A-Za-z_]", "", name)
        if not symbol[3:] or symbol in custom_symbols:
            raise MapScriptGenerationError(f"FunctionDef 符号无效或重复: {symbol}")
        custom_symbols.add(symbol)
        parameters = []
        for ref in element.findall("Parameter"):
            definition = elements.get(ref.get("Id"))
            if definition is None or definition.get("Type") != "ParamDef":
                raise MapScriptGenerationError(f"ParamDef 缺失: {ref.get('Id')}")
            parameter_name = definition.findtext("Identifier")
            parameter_type = definition.find("ParameterType/Type")
            if not parameter_name or parameter_type is None:
                raise MapScriptGenerationError(f"ParamDef 缺少名称或类型: {ref.get('Id')}")
            galaxy_type = TYPE_ALIASES.get(
                parameter_type.get("Value"), parameter_type.get("Value"))
            parameter_symbol = "lp_" + re.sub(r"[^0-9A-Za-z_]", "", parameter_name)
            if not parameter_symbol[3:]:
                raise MapScriptGenerationError(f"ParamDef 符号无效: {parameter_name}")
            parameter_symbols[ref.get("Id")] = parameter_symbol
            parameter_types[ref.get("Id")] = galaxy_type
            parameters.append(f"{galaxy_type} {parameter_symbol}")
        local_ids = []
        local_symbols = set()
        for ref in element.findall("Variable"):
            variable_id = ref.get("Id")
            if variable_id not in variable_types or variable_id in variable_symbols:
                raise MapScriptGenerationError(f"函数局部 Variable 缺失或重复: {variable_id}")
            variable_name = names.get(f"Variable/Name/{variable_id}")
            if not variable_name:
                raise MapScriptGenerationError(f"函数局部 Variable 缺少名称: {variable_id}")
            local_var_symbol = variable_symbol(variable_name, "lv_")
            if local_var_symbol in local_symbols:
                raise MapScriptGenerationError(f"函数局部 Variable 符号重复: {local_var_symbol}")
            local_symbols.add(local_var_symbol)
            variable_symbols[variable_id] = local_var_symbol
            local_ids.append(variable_id)
        body_ids = [ref.get("Id") for ref in element.findall("FunctionCall")]
        if return_type != "void":
            has_return = any(
                (elements.get(call_id) is not None
                 and elements[call_id].find("FunctionDef") is not None
                 and elements[call_id].find("FunctionDef").get("Library") == "Ntve"
                 and elements[call_id].find("FunctionDef").get("Id") == "00000097")
                for call_id in body_ids)
            if not has_return:
                raise MapScriptGenerationError(
                    f"非 void FunctionDef 缺少 Return 调用: {function_id}")
        key = f":{function_id}"
        function_names[key] = symbol
        function_specs[key] = {"parameters": parameters, "return_type": return_type}
        custom_functions.append(
            (function_id, name, symbol, return_type, parameters, local_ids, body_ids))
    library_inits = library_inits or {"Ntve": "libNtve_InitLib"}
    library_includes = library_includes or {"Ntve": 'include "TriggerLibs/NativeLib"'}
    for library, initializer in library_inits.items():
        if not re.fullmatch(r"[A-Za-z_]\w*", initializer):
            raise MapScriptGenerationError(
                f"库初始化函数不是合法 Galaxy 标识符: {library}:{initializer}")
    for library, include in library_includes.items():
        if not re.fullmatch(r'include\s+"[^"\r\n]+"', include):
            raise MapScriptGenerationError(f"库 include 格式无效: {library}:{include}")

    def render_call(call_id: str, implicit_trigger: str | None = None,
                    depth: int = 0, as_expression: bool = False,
                    return_type: str | None = None) -> str:
        if depth > 16:
            raise MapScriptGenerationError("Param 表达式嵌套过深或存在循环")
        call = elements.get(call_id)
        if call is None or call.get("Type") != "FunctionCall":
            raise MapScriptGenerationError(f"FunctionCall 缺失: {call_id}")
        definition = call.find("FunctionDef")
        if definition is None:
            raise MapScriptGenerationError(f"FunctionCall 缺少 FunctionDef: {call_id}")
        library = definition.get("Library") or ""
        function_id = definition.get("Id")
        key = f"{library}:{function_id}"
        is_return = library == "Ntve" and function_id == "00000097"
        if is_return:
            if return_type in (None, "void"):
                raise MapScriptGenerationError("Return 调用不在非 void 函数体中")
            name = "Return"
        else:
            name = function_names.get(key)
            if not name:
                raise MapScriptGenerationError(f"缺少原生函数名映射: {key}")
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise MapScriptGenerationError(f"原生函数名不是合法 Galaxy 标识符: {name!r}")
        if library and (library not in library_inits or library not in library_includes):
            raise MapScriptGenerationError(f"暂不支持函数库: {library}")
        spec = (function_specs or {}).get(key)
        expected = ([f"{return_type} val"] if is_return
                    else spec["parameters"] if spec else None)
        parameter_refs = []
        for child in call:
            if child.tag == "FunctionDef":
                continue
            if child.tag != "Parameter":
                raise MapScriptGenerationError(
                    f"暂不支持 FunctionCall 子元素: {child.tag}")
            parameter_refs.append(child)
        if expected is not None and len(parameter_refs) != len(expected):
            raise MapScriptGenerationError(
                f"函数 {name} 参数数量 {len(parameter_refs)} 与签名 {len(expected)} 不符")
        arguments = []
        for index, child in enumerate(parameter_refs):
            parameter = elements.get(child.get("Id"))
            if parameter is None or parameter.get("Type") != "Param":
                raise MapScriptGenerationError(
                    f"Parameter 元素缺失: {child.get('Id')}")
            expected_type = expected[index].split()[0] if expected is not None else None
            arguments.append(_parameter_value(
                parameter, trigger_symbols, expected_type, depth=depth + 1,
                render_call=render_call, elements=elements, function_specs=function_specs,
                variable_symbols=variable_symbols, variable_types=variable_types,
                parameter_symbols=parameter_symbols, parameter_types=parameter_types,
                preset_values=preset_values, return_type=return_type))
        if is_return:
            if as_expression or implicit_trigger is not None:
                raise MapScriptGenerationError("Return 不能作为表达式或事件调用")
            return f"return {arguments[0]};"
        if implicit_trigger is not None:
            arguments.insert(0, implicit_trigger)
        suffix = "" if as_expression else ";"
        return f"{name}({', '.join(arguments)}){suffix}"

    def render_condition(call_id: str) -> str:
        call = elements.get(call_id)
        definition = call.find("FunctionDef") if call is not None else None
        key = (f"{definition.get('Library') or ''}:{definition.get('Id')}"
               if definition is not None else "")
        spec = function_specs.get(key)
        if spec is None or spec.get("return_type") != "bool":
            raise MapScriptGenerationError(f"Condition 返回类型不是 bool: {call_id}")
        return render_call(call_id, as_expression=True)

    def render_variable_initializer(variable_id: str) -> str:
        parameter_id = variable_initializers.get(variable_id)
        if parameter_id is None:
            raise MapScriptGenerationError(f"Variable 初始化 Param 缺失: {variable_id}")
        parameter = elements.get(parameter_id)
        if parameter is None or parameter.get("Type") != "Param":
            raise MapScriptGenerationError(f"Variable 初始化 Param 缺失: {parameter_id}")
        return _parameter_value(
            parameter, trigger_symbols, variable_types[variable_id], depth=0,
            render_call=render_call, elements=elements, function_specs=function_specs,
            variable_symbols=variable_symbols, variable_types=variable_types,
            parameter_symbols=parameter_symbols, parameter_types=parameter_types,
            preset_values=preset_values)

    used_libraries = []
    for _, _, _, trigger in triggers:
        for ref in trigger:
            if ref.tag == "Variable":
                continue
            if ref.tag not in ("Event", "Action", "Condition"):
                raise MapScriptGenerationError(f"暂不支持 Trigger 子元素: {ref.tag}")
            call = elements.get(ref.get("Id"))
            if call is None or call.get("Type") != "FunctionCall":
                raise MapScriptGenerationError(f"FunctionCall 缺失: {ref.get('Id')}")
            definition = call.find("FunctionDef")
            if definition is None:
                raise MapScriptGenerationError(
                    f"FunctionCall 缺少 FunctionDef: {ref.get('Id')}")
            library = definition.get("Library")
            if library and library not in used_libraries:
                used_libraries.append(library)
    for _, _, _, _, _, _, body_ids in custom_functions:
        for call_id in body_ids:
            call = elements.get(call_id)
            definition = call.find("FunctionDef") if call is not None else None
            library = definition.get("Library") if definition is not None else None
            if library and library not in used_libraries:
                used_libraries.append(library)

    lines = [
        "//==================================================================================================",
        "// ",
        "// Generated Map Script",
        "// ",
        f"// Name:   {map_name}",
        "// ",
        "//==================================================================================================",
    ]
    lines.extend(library_includes[library] for library in used_libraries)
    lines.extend([
        "",
        "//--------------------------------------------------------------------------------------------------",
        "// Library Initialization",
        "//--------------------------------------------------------------------------------------------------",
        "void InitLibs () {",
    ])
    lines.extend(f"    {library_inits[library]}();" for library in used_libraries)
    lines.extend(["}", ""])
    if global_variable_ids:
        lines.extend([
            "//--------------------------------------------------------------------------------------------------",
            "// Global Variables",
            "//--------------------------------------------------------------------------------------------------",
        ])
        lines.extend(f"{variable_types[variable_id]} {variable_symbols[variable_id]};"
                     for variable_id in global_variable_ids)
        lines.extend(["", "void InitGlobals () {"])
        for variable_id in global_variable_ids:
            if variable_id in variable_initializers:
                lines.append(
                    f"    {variable_symbols[variable_id]} = "
                    f"{render_variable_initializer(variable_id)};")
        lines.extend(["}", ""])
    if custom_functions:
        lines.extend([
            "//--------------------------------------------------------------------------------------------------",
            "// Global Function Declarations",
            "//--------------------------------------------------------------------------------------------------",
        ])
        for _, _, symbol, return_type, parameters, _, _ in custom_functions:
            lines.append(f"{return_type} {symbol} ({', '.join(parameters)});")
        lines.append("")
    lines.extend([
        "//--------------------------------------------------------------------------------------------------",
        "// Trigger Variables",
        "//--------------------------------------------------------------------------------------------------",
    ])
    lines.extend(f"trigger {symbol};" for _, _, symbol, _ in triggers)
    if custom_functions:
        lines.extend([
            "",
            "//--------------------------------------------------------------------------------------------------",
            "// Global Functions",
            "//--------------------------------------------------------------------------------------------------",
        ])
        for _, _, symbol, return_type, parameters, local_ids, body_ids in custom_functions:
            lines.append(f"{return_type} {symbol} ({', '.join(parameters)}) {{")
            if local_ids:
                lines.append("    // Variable Declarations")
                lines.extend(f"    {variable_types[variable_id]} {variable_symbols[variable_id]};"
                             for variable_id in local_ids)
                lines.append("")
            lines.append("    // Automatic Variable Declarations")
            initialized_locals = [variable_id for variable_id in local_ids
                                  if variable_id in variable_initializers]
            if initialized_locals:
                lines.append("    // Variable Initialization")
                for variable_id in initialized_locals:
                    lines.append(
                        f"    {variable_symbols[variable_id]} = "
                        f"{render_variable_initializer(variable_id)};")
                lines.append("")
            for call_id in body_ids:
                lines.append(f"    {render_call(call_id, return_type=return_type)}")
            lines.extend(["}", ""])
    for trigger_id, name, symbol, trigger in triggers:
        lines.extend([
            "",
            "//--------------------------------------------------------------------------------------------------",
            f"// Trigger: {name}",
            "//--------------------------------------------------------------------------------------------------",
            f"bool {symbol}_Func (bool testConds, bool runActions) {{",
        ])
        local_ids = trigger_locals[trigger_id]
        if local_ids:
            lines.append("    // Variable Declarations")
            lines.extend(f"    {variable_types[variable_id]} {variable_symbols[variable_id]};"
                         for variable_id in local_ids)
            lines.append("")
        lines.append("    // Automatic Variable Declarations")
        initialized_locals = [variable_id for variable_id in local_ids
                              if variable_id in variable_initializers]
        if initialized_locals:
            lines.append("    // Variable Initialization")
            for variable_id in initialized_locals:
                lines.append(
                    f"    {variable_symbols[variable_id]} = "
                    f"{render_variable_initializer(variable_id)};")
            lines.append("")
        conditions = trigger.findall("Condition")
        if conditions:
            lines.extend(["    // Conditions", "    if (testConds) {"])
            for ref in conditions:
                lines.extend([
                    f"        if (!({render_condition(ref.get('Id'))})) {{",
                    "            return false;",
                    "        }",
                ])
            lines.extend(["    }", ""])
        lines.extend([
            "    // Actions",
            "    if (!runActions) {",
            "        return true;",
            "    }",
            "",
        ])
        for ref in trigger.findall("Action"):
            lines.append(f"    {render_call(ref.get('Id'))}")
        lines.extend([
            "    return true;",
            "}",
            "",
            "//--------------------------------------------------------------------------------------------------",
            f"void {symbol}_Init () {{",
            f'    {symbol} = TriggerCreate("{symbol}_Func");',
        ])
        for ref in trigger.findall("Event"):
            lines.append(f"    {render_call(ref.get('Id'), symbol)}")
        lines.extend([
            "}",
            "",
        ])
    lines.extend([
        "//--------------------------------------------------------------------------------------------------",
        "// Trigger Initialization",
        "//--------------------------------------------------------------------------------------------------",
        "void InitTriggers () {",
    ])
    lines.extend(f"    {symbol}_Init();" for _, _, symbol, _ in triggers)
    lines.extend([
        "}",
        "",
        "//--------------------------------------------------------------------------------------------------",
        "// Map Initialization",
        "//--------------------------------------------------------------------------------------------------",
        "void InitMap () {",
        "    InitLibs();",
    ])
    if global_variable_ids:
        lines.append("    InitGlobals();")
    lines.extend([
        "    InitTriggers();",
        "}",
        "",
    ])
    return "\r\n".join(lines).encode("utf-8")
