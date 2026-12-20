"""Набор функций для сборки модели в IFC4 (ifcopenshell): проект, этажи, материалы, объёмные тела,
слои стен, проёмы с заполнением. Используют build_eh.py и следующие скрипты сборки.

Размеры — в миллиметрах (как в params.py); в IFC записываются метры. Все элементы имеют нулевое
размещение, координаты тел абсолютные (система координат SketchUp, ось Z вверх).
Работает в режиме `python` (scripts/run.sh python …).
"""
import os
import uuid

import ifcopenshell
import ifcopenshell.guid
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.layer
import ifcopenshell.api.material
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.api.type
import ifcopenshell.api.unit

M = 0.001   # не размер: мм → м
HEADER_STAMP = "2000-01-01T00:00:00"   # постоянная «дата» в заголовке IFC; настоящую дату сборки хранит git


def stable_guid(file_name, key):
    """GlobalId (22 знака) из имени файла и ключа объекта «класс|имя»."""
    return ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, "dream_home/%s/%s" % (file_name, key)).hex)


def stable_problems(g, file_name):
    """Нарушения постоянства в записанном файле g: список строк (пустой — всё в порядке)."""
    bad = []
    if g.header.file_name.name != file_name or g.header.file_name.time_stamp != HEADER_STAMP:
        bad.append("заголовок: %s, %s" % (g.header.file_name.name, g.header.file_name.time_stamp))
    for e in g.by_type("IfcElement") + g.by_type("IfcSpatialElement"):
        if e.GlobalId != stable_guid(file_name, "%s|%s" % (e.is_a(), e.Name)):
            bad.append(e.Name)
    return bad


def stabilize(f, file_name):
    """Постоянные GlobalId и заголовок: одинаковый вход даёт побайтно одинаковый файл.

    GlobalId считается из имени файла, класса и имени объекта (uuid5), поэтому у элемента с тем же
    именем он не меняется от сборки к сборке. У безымянных объектов (связи, наборы свойств) в ключ
    добавляется порядковый номер среди одинаковых. Приём — docs/api-notes.md.
    """
    seen = {}
    for ent in sorted(f.by_type("IfcRoot"), key=lambda e: e.id()):
        key = "%s|%s" % (ent.is_a(), ent.Name or "")
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            key += "#%d" % seen[key]
        ent.GlobalId = stable_guid(file_name, key)
    header = f.header.file_name
    header.name = file_name
    header.time_stamp = HEADER_STAMP


class Kit:
    def __init__(self, project_name):
        self.f = ifcopenshell.api.project.create_file(version="IFC4")
        f = self.f
        self.project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=project_name)
        units = [ifcopenshell.api.unit.add_si_unit(f, unit_type=t) for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")]
        ifcopenshell.api.unit.assign_unit(f, units=units)   # метры, м², м³
        model = ifcopenshell.api.context.add_context(f, context_type="Model")
        self.body = ifcopenshell.api.context.add_context(
            f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model)
        # Ось стены — линия в плане (представление «Axis»): по ней BIM-программы и редакторы узнают
        # длину и направление стены, не разбирая тела слоёв
        self.axis_context = ifcopenshell.api.context.add_context(
            f, context_type="Model", context_identifier="Axis", target_view="GRAPH_VIEW", parent=model)
        self.materials = {}     # имя → (IfcMaterial, IfcSurfaceStyle)
        self.layers = {}        # имя слоя → IfcPresentationLayerAssignment
        self.storeys = {}
        self.counters = {}
        self.site = self.building = None

    # --- структура -------------------------------------------------------------------------
    def structure(self, site_code, site_desc, building_code, building_desc, storeys):
        """storeys: [(код, описание, отметка_мм)]. Создаёт участок → здание → этажи."""
        f = self.f
        self.site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name=site_code)
        self.site.Description = site_desc
        ifcopenshell.api.aggregate.assign_object(f, products=[self.site], relating_object=self.project)
        self.building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=building_code)
        self.building.Description = building_desc
        ifcopenshell.api.aggregate.assign_object(f, products=[self.building], relating_object=self.site)
        for code, desc, elev in storeys:
            s = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="%s_%s" % (building_code, code))
            s.Description = desc
            s.Elevation = elev * M
            ifcopenshell.api.aggregate.assign_object(f, products=[s], relating_object=self.building)
            self.storeys[code] = s

    # --- материалы ---------------------------------------------------------------------------
    def material(self, name, rgb, transparency=0.0, source=None):
        """Материал с цветом. source — откуда известно, что материал такой; пишется в описание материала в IFC."""
        if name in self.materials:
            return self.materials[name]
        f = self.f
        mat = ifcopenshell.api.material.add_material(f, name=name)
        mat.Description = source
        style = ifcopenshell.api.style.add_style(f, name=name)
        ifcopenshell.api.style.add_surface_style(
            f, style=style, ifc_class="IfcSurfaceStyleShading",
            attributes={"SurfaceColour": {"Name": None, "Red": rgb[0], "Green": rgb[1], "Blue": rgb[2]},
                        "Transparency": float(transparency)})
        ifcopenshell.api.style.assign_material_style(f, material=mat, style=style, context=self.body)
        self.materials[name] = (mat, style)
        return self.materials[name]

    # --- тела ----------------------------------------------------------------------------------
    def box(self, x0, y0, z0, x1, y1, z1):
        """Параллелепипед по двум углам (мм) как выдавленный прямоугольник."""
        f = self.f
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        if min(dx, dy, dz) <= 0:
            raise ValueError("пустой параллелепипед: %s" % ((x0, y0, z0, x1, y1, z1),))
        prof = f.createIfcRectangleProfileDef(
            "AREA", None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint(((x0 + x1) / 2 * M, (y0 + y1) / 2 * M))),
            dx * M, dy * M)
        pos = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, z0 * M)))
        return f.createIfcExtrudedAreaSolid(prof, pos, f.createIfcDirection((0.0, 0.0, 1.0)), dz * M)

    def mesh(self, triangles_mm):
        """Тело из треугольников (K×3×3, мм): для кровли."""
        import numpy as np
        f = self.f
        t = np.asarray(triangles_mm, dtype=float) * M
        # не размер: три координаты точки; округление до шестого знака метра, чтобы одинаковые точки слились
        pts, inv = np.unique(np.round(t.reshape(-1, 3), 6), axis=0, return_inverse=True)
        plist = f.createIfcCartesianPointList3D([tuple(map(float, p)) for p in pts])
        idx = [tuple(int(i) + 1 for i in tri) for tri in inv.reshape(-1, 3)]      # не размер: три вершины треугольника
        return f.createIfcTriangulatedFaceSet(plist, None, False, idx, None)

    def name_for(self, prefix, typ):
        key = (prefix, typ)
        self.counters[key] = self.counters.get(key, 0) + 1
        return "%s_%s_%02d" % (prefix, typ, self.counters[key])

    # --- элементы --------------------------------------------------------------------------------
    def element(self, ifc_class, name, desc, parts, storey=None, predefined=None, object_type=None,
                layer=None, sizes=None, layer_set=None, layer_offset=None):
        """parts: [(тело, имя материала)]. layer_set: [(имя материала, толщина мм)] — слои стены.
        layer_offset (мм): если задан, слои привязаны к оси стены (IfcMaterialLayerSetUsage) — первый слой
        начинается на этом расстоянии от оси (у стены с осью посередине толщины это −толщина/2).
        sizes: [(размер, статус, источник)] — из каких размеров собран элемент (см. put_sizes).

        storey=None — без привязки к этажу.
        """
        f = self.f
        ent = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_class, name=name, predefined_type=predefined)
        ent.Description = desc
        if object_type and hasattr(ent, "ObjectType"):
            ent.ObjectType = object_type
        ifcopenshell.api.geometry.edit_object_placement(f, product=ent)
        items = [p[0] for p in parts]
        rep_type = "Tessellation" if items[0].is_a("IfcTessellatedFaceSet") else "SweptSolid"
        rep = f.createIfcShapeRepresentation(self.body, "Body", rep_type, items)
        for item, mname in parts:
            ifcopenshell.api.style.assign_item_style(f, item=item, style=self.materials[mname][1])
        ifcopenshell.api.geometry.assign_representation(f, product=ent, representation=rep)
        if layer_set:
            lset = ifcopenshell.api.material.add_material_set(f, name=name, set_type="IfcMaterialLayerSet")
            for mname, thick in layer_set:
                ly = ifcopenshell.api.material.add_layer(f, layer_set=lset, material=self.materials[mname][0], name=mname)
                ifcopenshell.api.material.edit_layer(f, layer=ly, attributes={"LayerThickness": thick * M})
            if layer_offset is None:
                ifcopenshell.api.material.assign_material(f, products=[ent], type="IfcMaterialLayerSet", material=lset)
            else:
                rel = ifcopenshell.api.material.assign_material(
                    f, products=[ent], type="IfcMaterialLayerSetUsage", material=lset)
                rel = rel[0] if isinstance(rel, list) else rel
                usage = rel.RelatingMaterial
                usage.LayerSetDirection, usage.DirectionSense = "AXIS2", "POSITIVE"
                usage.OffsetFromReferenceLine = layer_offset * M
        else:
            names = list(dict.fromkeys(p[1] for p in parts))
            if len(names) == 1:
                ifcopenshell.api.material.assign_material(f, products=[ent], type="IfcMaterial",
                                                          material=self.materials[names[0]][0])
            else:
                cset = ifcopenshell.api.material.add_material_set(f, name=name, set_type="IfcMaterialConstituentSet")
                for mname in names:
                    ifcopenshell.api.material.add_constituent(f, constituent_set=cset,
                                                              material=self.materials[mname][0], name=mname)
                ifcopenshell.api.material.assign_material(f, products=[ent], type="IfcMaterialConstituentSet",
                                                          material=cset)
        if storey is not None:
            ifcopenshell.api.spatial.assign_container(f, products=[ent], relating_structure=self.storeys[storey])
        if sizes:
            self.put_sizes(ent, sizes)
        if layer:
            if layer not in self.layers:
                self.layers[layer] = ifcopenshell.api.layer.add_layer(f, name=layer)
            ifcopenshell.api.layer.assign_layer(f, items=[rep], layer=self.layers[layer])
        return ent

    def axis(self, ent, p0, p1):
        """Ось элемента: отрезок в плане от p0 до p1 (мм, мировые координаты — размещение у элементов нулевое)."""
        f = self.f
        line = f.createIfcPolyline([f.createIfcCartesianPoint((p0[0] * M, p0[1] * M)),
                                    f.createIfcCartesianPoint((p1[0] * M, p1[1] * M))])
        rep = f.createIfcShapeRepresentation(self.axis_context, "Axis", "Curve2D", [line])
        ifcopenshell.api.geometry.assign_representation(f, product=ent, representation=rep)
        return rep

    def space(self, name, long_name, desc, polygon_mm, z0, z1, storey):
        """Помещение (IfcSpace): контур в плане [(x, y)] мм, выдавленный от z0 до z1; входит в этаж storey."""
        f = self.f
        ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace", name=name, predefined_type="INTERNAL")
        ent.LongName, ent.Description = long_name, desc
        ent.CompositionType = "ELEMENT"
        ifcopenshell.api.geometry.edit_object_placement(f, product=ent)
        pts = [f.createIfcCartesianPoint((x * M, y * M)) for x, y in polygon_mm]
        pts.append(pts[0])
        prof = f.createIfcArbitraryClosedProfileDef("AREA", None, f.createIfcPolyline(pts))
        pos = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, z0 * M)))
        body = f.createIfcExtrudedAreaSolid(prof, pos, f.createIfcDirection((0.0, 0.0, 1.0)), (z1 - z0) * M)
        rep = f.createIfcShapeRepresentation(self.body, "Body", "SweptSolid", [body])
        ifcopenshell.api.geometry.assign_representation(f, product=ent, representation=rep)
        ifcopenshell.api.aggregate.assign_object(f, products=[ent], relating_object=self.storeys[storey])
        return ent

    def type(self, ifc_class, name, desc, predefined, kind, tag=None):
        """Тип элементов (IfcWallType, IfcWindowType, IfcDoorType): имя, описание, вид словами (ElementType), марка (Tag)."""
        t = ifcopenshell.api.root.create_entity(self.f, ifc_class=ifc_class, name=name, predefined_type=predefined)
        t.Description, t.ElementType, t.Tag = desc, kind, tag
        return t

    def assign_type(self, elements, type_):
        """Назначает тип. Библиотека при этом стирает у самих элементов PredefinedType и ObjectType: они читаются с типа."""
        ifcopenshell.api.type.assign_type(self.f, related_objects=elements, relating_type=type_)

    def common(self, ent, pset_name, properties):
        """Стандартный набор свойств buildingSMART (Pset_WallCommon и т. п.): типы значений берутся из его шаблона."""
        pset = ifcopenshell.api.pset.add_pset(self.f, product=ent, name=pset_name)
        ifcopenshell.api.pset.edit_pset(self.f, pset=pset, properties=properties)

    def put_sizes(self, ent, sizes):
        """Статус и источник каждого размера элемента. sizes: [(размер, статус, источник)].

        Два набора свойств с одинаковыми ключами: DH_Status (размер → статус) и DH_Source (размер → источник).
        Источник пишется как IfcText: строка IfcLabel по стандарту не длиннее 255 знаков, а источники бывают длиннее.
        """
        f = self.f
        names = [n for n, _, _ in sizes]
        if len(set(names)) != len(names):
            raise ValueError("%s: размер записан дважды: %s" % (ent.Name, sorted(n for n in set(names) if names.count(n) > 1)))
        status = ifcopenshell.api.pset.add_pset(f, product=ent, name="DH_Status")
        ifcopenshell.api.pset.edit_pset(f, pset=status, properties={n: s for n, s, _ in sizes})
        source = ifcopenshell.api.pset.add_pset(f, product=ent, name="DH_Source")
        ifcopenshell.api.pset.edit_pset(f, pset=source, properties={n: f.create_entity("IfcText", src) for n, _, src in sizes})

    def opening(self, wall, name, box_mm, desc, sizes=None):
        """Проём в стене: IfcOpeningElement и связь «вырезает» (IfcRelVoidsElement)."""
        f = self.f
        op = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=name, predefined_type="OPENING")
        op.Description = desc
        ifcopenshell.api.geometry.edit_object_placement(f, product=op)
        rep = f.createIfcShapeRepresentation(self.body, "Body", "SweptSolid", [self.box(*box_mm)])
        ifcopenshell.api.geometry.assign_representation(f, product=op, representation=rep)
        ifcopenshell.api.feature.add_feature(f, feature=op, element=wall)
        if sizes:
            self.put_sizes(op, sizes)
        return op

    def fill(self, opening, element):
        ifcopenshell.api.feature.add_filling(self.f, opening=opening, element=element)

    def save(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        stabilize(self.f, os.path.basename(path))
        self.f.write(path)
