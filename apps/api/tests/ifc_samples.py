"""Generátor malých IFC modelov pre testy (ifcopenshell.api) – žiadne cudzie súbory."""
import ifcopenshell.api as api


def make_ifc(walls: int = 2, slab_area: float = 50.0, extra_guid: str | None = None, schema: str = "IFC4") -> bytes:
    f = api.run("project.create_file", version=schema)
    if schema == "IFC2X3":   # IFC2X3 vyžaduje históriu vlastníka pri každom objekte
        import ifcopenshell.api.owner.settings as ows

        person = api.run("owner.add_person", f)
        org = api.run("owner.add_organisation", f)
        api.run("owner.add_person_and_organisation", f, person=person, organisation=org)
        api.run("owner.add_application", f)
        ows.get_user = lambda g: (g.by_type("IfcPersonAndOrganization") or [None])[0]
        ows.get_application = lambda g: (g.by_type("IfcApplication") or [None])[0]
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Test stavba")
    units = [api.run("unit.add_si_unit", f, unit_type=t) for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")]
    api.run("unit.assign_unit", f, units=units)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="Pozemok")
    building = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Objekt A")
    s1 = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="1.NP")
    s2 = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="2.NP")
    api.run("aggregate.assign_object", f, relating_object=project, products=[site])
    api.run("aggregate.assign_object", f, relating_object=site, products=[building])
    api.run("aggregate.assign_object", f, relating_object=building, products=[s1, s2])

    concrete = api.run("material.add_material", f, name="Betón C25/30")
    brick = api.run("material.add_material", f, name="Tehla Porotherm 30")
    wtype = api.run("root.create_entity", f, ifc_class="IfcWallType", name="Obvodová stena 300")
    api.run("material.assign_material", f, products=[wtype], material=brick)

    for i in range(walls):
        w = api.run("root.create_entity", f, ifc_class="IfcWall", name=f"Stena {i + 1}")
        if extra_guid and i == 0:
            w.GlobalId = extra_guid
        api.run("spatial.assign_container", f, relating_structure=s1 if i % 2 == 0 else s2, products=[w])
        api.run("type.assign_type", f, related_objects=[w], relating_type=wtype)
        q = api.run("pset.add_qto", f, product=w, name="Qto_WallBaseQuantities")
        api.run("pset.edit_qto", f, qto=q, properties={"Length": 5.0, "NetSideArea": 12.5, "NetVolume": 3.75})

    slab = api.run("root.create_entity", f, ifc_class="IfcSlab", name="Strop nad 1.NP")
    api.run("spatial.assign_container", f, relating_structure=s1, products=[slab])
    api.run("material.assign_material", f, products=[slab], material=concrete)
    q = api.run("pset.add_qto", f, product=slab, name="Qto_SlabBaseQuantities")
    api.run("pset.edit_qto", f, qto=q, properties={"NetArea": slab_area, "NetVolume": slab_area * 0.2})

    col = api.run("root.create_entity", f, ifc_class="IfcColumn", name="Stĺp S1")
    api.run("spatial.assign_container", f, relating_structure=s1, products=[col])
    api.run("root.create_entity", f, ifc_class="IfcOpeningElement", name="Otvor")  # nemá byť medzi prvkami
    return f.to_string().encode()
