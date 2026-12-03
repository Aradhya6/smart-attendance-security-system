"""
Student repository for data access.
"""
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app.models.face_embedding import FaceEmbedding
from backend.app.models.student import Student
from backend.app.models.user import User


class StudentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, student_uuid: uuid.UUID) -> Optional[Student]:
        return self.db.get(Student, student_uuid)

    def get_by_student_id(self, student_id: str) -> Optional[Student]:
        stmt = select(Student).where(Student.student_id == student_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_linked_email(self, student_uuid: uuid.UUID) -> Optional[str]:
        stmt = select(User.email).where(User.student_id == student_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_linked_emails_map(self, student_uuids: List[uuid.UUID]) -> dict[uuid.UUID, Optional[str]]:
        if not student_uuids:
            return {}
        rows = self.db.execute(
            select(User.student_id, User.email).where(User.student_id.in_(student_uuids))
        ).all()
        return {sid: email for sid, email in rows if sid is not None}

    def generate_next_uvu_id(self) -> str:
        """Generate a concurrency-safe UUID<YY><NNN> login ID via PostgreSQL sequence."""
        self.db.execute(text("CREATE SEQUENCE IF NOT EXISTS uvu_student_id_seq START WITH 1 INCREMENT BY 1"))
        year_2d = datetime.now(timezone.utc).strftime("%y")
        while True:
            seq_val = int(self.db.execute(text("SELECT nextval('uvu_student_id_seq')")).scalar_one())
            candidate = f"UUID{year_2d}{seq_val:03d}"
            existing_student = self.get_by_student_id(candidate)
            existing_user = self.db.execute(
                select(User.id).where(User.username == candidate)
            ).scalar_one_or_none()
            if existing_student is None and existing_user is None:
                return candidate

    def get_face_stats(self, student_uuid: uuid.UUID) -> Tuple[bool, int]:
        stmt = select(func.count(FaceEmbedding.id)).where(
            FaceEmbedding.student_id == student_uuid,
            FaceEmbedding.is_active.is_(True),
        )
        count = self.db.execute(stmt).scalar_one() or 0
        return (count > 0, count)

    def list_students(
        self,
        q: Optional[str] = None,
        department: Optional[str] = None,
        year: Optional[int] = None,
        status: Optional[str] = None,
        page: int = 1,
        size: int = 20,
    ) -> Tuple[List[Tuple[Student, int]], int]:
        query = select(Student)

        if q:
            term = f"%{q.lower().strip()}%"
            query = query.where(
                (func.lower(Student.name).like(term))
                | (func.lower(Student.student_id).like(term))
            )
        if department:
            query = query.where(Student.department == department)
        if year is not None:
            query = query.where(Student.year == year)
        if status:
            query = query.where(Student.status == status)

        # Count total
        count_stmt = select(func.count()).select_from(query.subquery())
        total = self.db.execute(count_stmt).scalar_one()

        # Paging + ordering
        query = query.order_by(Student.student_id.asc())
        query = query.offset((page - 1) * size).limit(size)
        students = self.db.execute(query).scalars().all()

        # Fetch face sample counts for each student
        result: List[Tuple[Student, int]] = []
        for s in students:
            _, count = self.get_face_stats(s.id)
            result.append((s, count))

        return result, total

    def create(
        self,
        student_id: str,
        name: str,
        department: str,
        year: int,
        consent: bool,
        consent_version: Optional[str],
        created_by: Optional[uuid.UUID],
        commit: bool = True,
    ) -> Student:
        consent_time = datetime.now(timezone.utc) if consent else None
        student = Student(
            student_id=student_id,
            name=name,
            department=department,
            year=year,
            status="ACTIVE",
            consent_given_at=consent_time,
            consent_version=consent_version if consent else None,
            created_by=created_by,
        )
        self.db.add(student)
        if commit:
            self.db.commit()
            self.db.refresh(student)
        else:
            self.db.flush()
        return student

    def update(
        self,
        student: Student,
        name: Optional[str] = None,
        department: Optional[str] = None,
        year: Optional[int] = None,
        status: Optional[str] = None,
        consent: Optional[bool] = None,
        consent_version: Optional[str] = None,
    ) -> Student:
        if name is not None:
            student.name = name
        if department is not None:
            student.department = department
        if year is not None:
            student.year = year
        if status is not None:
            student.status = status
        if consent is not None:
            if consent:
                student.consent_given_at = datetime.now(timezone.utc)
                student.consent_version = consent_version or student.consent_version or "v1.0"
            else:
                student.consent_given_at = None
                student.consent_version = None

        self.db.commit()
        self.db.refresh(student)
        return student

    def deactivate(self, student: Student) -> Student:
        student.status = "INACTIVE"
        # Deactivate associated face embeddings
        embeddings = self.db.execute(
            select(FaceEmbedding).where(FaceEmbedding.student_id == student.id)
        ).scalars().all()
        for emb in embeddings:
            emb.is_active = False
        self.db.commit()
        self.db.refresh(student)
        return student
