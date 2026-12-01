from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass  # clase base de todos los modelos (como @Entity); no necesita nada adentro
