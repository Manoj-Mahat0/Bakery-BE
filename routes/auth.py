from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from jose import jwt
from db import get_db
from models.user import User
from schemas.user import SignupSchema, LoginSchema

router = APIRouter()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

SECRET_KEY = "supersecretkey"  # Change in prod
ALGORITHM = "HS256"

def hash_dob(dob: str):
    return pwd_context.hash(dob)

def is_bcrypt_hash(value: str) -> bool:
    return isinstance(value, str) and value.startswith("$2")

def verify_dob(plain: str, stored: str):
    if not stored:
        return False
    if is_bcrypt_hash(stored):
        try:
            return pwd_context.verify(plain, stored)
        except Exception:
            return False
    # Fallback for legacy plaintext DOBs
    return plain == stored

@router.post("/signup")
def signup(data: SignupSchema, db: Session = Depends(get_db)):
    existing = db.query(User).filter(
        (User.phone_number == data.phone_number) | (User.email == data.email)
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Phone or Email already registered")
    
    hashed_dob = hash_dob(data.dob)
    new_user = User(**data.dict(exclude={"dob"}), dob=hashed_dob)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"message": "Signup successful", "user": new_user.name, "role": new_user.role}


@router.post("/login")
def login(data: LoginSchema, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.phone_number == data.phone_number).first()
    if not user or not verify_dob(data.dob, user.dob):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # If the DOB matched via plaintext comparison, migrate it to a bcrypt hash
    if user and user.dob and not is_bcrypt_hash(user.dob) and data.dob == user.dob:
        user.dob = hash_dob(data.dob)
        db.commit()
        db.refresh(user)

    token_data = {
        "sub": user.phone_number,
        "role": user.role,
        "name": user.name,
        "id": user.id  # Optional: encode in JWT too if needed
    }
    token = jwt.encode(token_data, SECRET_KEY, algorithm=ALGORITHM)
    
    return {
        "access_token": token,
        "user": user.name,
        "role": user.role,
        "id": user.id  # ✅ Add this line
    }

