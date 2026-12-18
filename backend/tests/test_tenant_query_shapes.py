"""Every ORM and Core query shape is confined to the current pharmacy."""


def test_all_query_shapes_are_confined_to_current_pharmacy():
    from sqlalchemy import create_engine, func, select, text, update, exists, and_
    from sqlalchemy.orm import sessionmaker, aliased, selectinload, joinedload
    from app.core.database import Base
    import app.models  # noqa
    from app.core.tenancy import pharmacy_scope, unscoped
    from app.models.pharmacy_profile import PharmacyProfile
    from app.models.patient_registry import Patient, PatientClinicalFact

    e = create_engine("sqlite://")
    Base.metadata.create_all(e)
    s = sessionmaker(bind=e)()


    def prof(i):
        return PharmacyProfile(id=i, name=i, license_number="1", superintendent_pharmacist_name="x",
                               superintendent_pharmacist_pin="1", address="a", locality="l", phone="1", email="e")


    with unscoped(s):
        s.add_all([prof("A"), prof("B")])
        s.commit()
    for pid in ("A", "B"):
        with pharmacy_scope(s, pid):
            p = Patient(id="pat" + pid, first_name="p" + pid, last_name="x", patient_identifier="PT-" + pid)
            p.clinical_facts = [PatientClinicalFact(category="ALLERGY", fact_key="k" + pid, fact_display="d")]
            s.add(p)
            s.commit()
    # A cross-tenant fact attached to A's patient but owned by B would be a data bug; not tested here.


    failures = []


    def show(label, fn, expect):
        try:
            got = fn()
        except Exception as ex:  # noqa: BLE001 - any error is a failure of the confinement
            got = "ERR " + type(ex).__name__ + " " + str(ex)[:60]
        if got != expect:
            failures.append(f"{label}: expected {expect!r}, got {got!r}")


    F = PatientClinicalFact
    with pharmacy_scope(s, "A"):
        show("query.count()", lambda: s.query(Patient).count(), 1)
        show("select count select_from", lambda: s.execute(select(func.count()).select_from(Patient)).scalar(), 1)
        show("count select_from query", lambda: s.query(func.count()).select_from(Patient).scalar(), 1)
        show("count(*) join", lambda: s.query(func.count(F.id)).select_from(Patient).join(F, F.patient_id == Patient.id).scalar(), 1)
        show("sum facts only entity", lambda: s.query(func.count()).select_from(F).scalar(), 1)
        show("outerjoin pairs", lambda: sorted(str(r) for r in s.query(Patient.id, F.fact_key).outerjoin(F, F.patient_id == Patient.id).all()), ["('patA', 'kA')"])
        show("exists subquery", lambda: [x.id for x in s.query(Patient).filter(exists().where(F.patient_id == Patient.id)).all()], ["patA"])
        show("in_ subquery", lambda: [r[0] for r in s.query(F.fact_key).filter(F.patient_id.in_(select(Patient.id))).all()], ["kA"])
        show("subquery() join", lambda: s.query(func.count()).select_from(select(Patient.id).subquery()).scalar(), 1)
        show("scalar subq col", lambda: s.query(select(func.count()).select_from(F).scalar_subquery()).scalar(), 1)
        show("group_by", lambda: s.query(F.category, func.count()).group_by(F.category).all(), [("ALLERGY", 1)])
        show("selectin", lambda: [len(p.clinical_facts) for p in s.query(Patient).options(selectinload(Patient.clinical_facts)).all()], [1])
        show("joinedload", lambda: [len(p.clinical_facts) for p in s.query(Patient).options(joinedload(Patient.clinical_facts)).all()], [1])
        show("alias", lambda: s.query(aliased(Patient)).count(), 1)
        show("exists() query", lambda: s.query(exists().where(Patient.id == "patB")).scalar(), False)
        show("core table select", lambda: s.execute(select(Patient.__table__.c.id)).all(), [("patA",)])
        show("union", lambda: len(s.query(Patient.id).union(s.query(Patient.id)).all()), 1)
        show("update", lambda: s.execute(update(Patient).values(first_name="Z")).rowcount, 1)
        show("delete", lambda: s.query(Patient).delete(synchronize_session=False), 1)
        s.rollback()


    assert not failures, "\n".join(failures)
