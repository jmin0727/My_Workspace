from typing import List, Optional
from sqlalchemy import String, ForeignKey, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


# 1. Base 클래스 정의 (모든 모델의 부모 클래스)
class Base(DeclarativeBase):
    pass


# 2. 모델(테이블) 정의 - 파이썬 타입 힌트 활용
class User(Base):
    __tablename__ = "users"

    # mapped_column을 사용하여 제약 조건 설정
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(100), unique=True)
    # create table users(
    #     id int primary key autoincrement,
    #     name varchar(50) not null,
    #     email varchar(100) unique );


    # 1:N 관계 정의 (User는 여러 개의 Post를 가질 수 있음)
    posts: Mapped[List["Post"]] = relationship(back_populates="author", cascade="all, delete-orphan")   # orphan : 부모 객체와 따로 떨어진 고아(?)까지 다 지워라
    # delete from post where author = 'hong';
    # delete from users where id = 'hong';


    def __repr__(self) -> str:
        return f"User(id={self.id!r}, name={self.name!r}, email={self.email!r})"


class Post(Base):
    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[str] = mapped_column(String(500))

    # 외래 키 설정
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    # 관계 정의 (Post는 하나의 User에 속함)
    author: Mapped["User"] = relationship(back_populates="posts")

    def __repr__(self) -> str:
        return f"Post(id={self.id!r}, title={self.title!r}, user_id={self.user_id!r})"


# ==========================================
# 실행 및 데이터베이스 조작 (CRUD) 예시
# ==========================================

# 3. 데이터베이스 엔진 생성 (여기서는 메모리 기반 SQLite 사용)
# 실제 DB 연결 시: "postgresql+psycopg2://user:pass@localhost/dbname" 등 사용
engine = create_engine("sqlite:///:memory:", echo=True)  # echo=True는 실행되는 SQL 로그를 보여줍니다.

# 4. 정의한 모델을 기반으로 실제 데이터베이스에 테이블 생성
Base.metadata.create_all(engine)

# 5. 세션 팩토리 설정
Session = sessionmaker(bind=engine)

# 데이터 조작을 위해 세션 열기
with Session() as session:
    print("\n--- 1. 데이터 삽입 (Create) ---")
    # 신규 유저 및 글 작성 (관계 매핑 이용)
    user1 = User(name="홍길동", email="gildong@example.com")
    post1 = Post(title="첫 번째 글", content="안녕하세요, 반갑습니다.", author=user1)
    post2 = Post(title="두 번째 글", content="SQLAlchemy 2.0 스타일 코드입니다.", author=user1)

    user2 = User(name="이순신", email="sunshin@example.com")

    # 세션에 객체 추가
    session.add_all([user1, user2])
    # 변경사항 데이터베이스에 반영
    session.commit()

with Session() as session:
    print("\n--- 2. 데이터 조회 (Read) ---")
    # 2.0 스타일: select() 함수와 session.scalars()를 함께 사용
    stmt = select(User).where(User.name == "홍길동")
    user = session.scalars(stmt).first()
    print(f"조회된 유저: {user}")
    if user:
        print(f"유저가 작성한 글 목록: {user.posts}")

    # 전체 유저 조회
    all_users = session.scalars(select(User)).all()
    print(f"전체 유저 수: {len(all_users)}명")

with Session() as session:
    print("\n--- 3. 데이터 수정 (Update) ---")
    # 수정할 데이터 조회
    stmt = select(User).where(User.name == "홍길동")
    user_to_update = session.scalars(stmt).first()

    if user_to_update:
        # 객체의 속성을 바꾸는 것만으로도 자동 감지되어 수정 준비 완료 (Dirty State)
        user_to_update.email = "hong_new@example.com"
        session.commit()
        print("이메일 수정 완료")

with Session() as session:
    print("\n--- 4. 데이터 삭제 (Delete) ---")
    # 삭제할 데이터 조회
    stmt = select(User).where(User.name == "이순신")
    user_to_delete = session.scalars(stmt).first()

    if user_to_delete:
        session.delete(user_to_delete)
        session.commit()
        print("유저 삭제 완료")

    # 삭제 결과 확인을 위해 전체 유저 다시 조회
    remained_users = session.scalars(select(User)).all()
    print(f"남은 유저: {remained_users}")