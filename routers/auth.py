
import models, schemas
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from security import (
    access,
    get_password_hash,
    verify_password,
    create_access_token
)
from database import get_db, unique_constraint_name
from fastapi.security import OAuth2PasswordRequestForm
from jose import jwt
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError


router = APIRouter(  
    prefix="/auth",
    tags=['Auth']        
)


@router.post("/register")
def register(user_in:schemas.CreateUser,db:Session=Depends(get_db)):
   
    exist_name=db.query(models.User).filter(models.User.name == user_in.name).first()
    if exist_name is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="username already taken" )

    exist_email=db.query(models.User).filter(models.User.email == user_in.email).first()
    if exist_email is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="email already taken" )
    
    local_part , domain = user_in.email.rsplit("@",1)
    prefix = f"{local_part}@"
    email_column = models.User.email

    legacy_match = db.query(models.User.id).filter(
        func.substr(email_column, 1, len(prefix))==prefix,
        func.lower(func.substr(email_column, len(prefix)+1))==domain
    ).first()
    if legacy_match is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="email already taken" )

    password=user_in.password
    hashed_password=get_password_hash(password)

    user=models.User(name=user_in.name,email=user_in.email,hash_password=hashed_password)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        detail = {
            "users_name_key": "username already taken",
            "users_email_key": "email already taken",
        }.get(unique_constraint_name(error))
        if detail is None:
            raise
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
        ) from error

    db.refresh(user)

    return {"message":f"success regist {user_in.name}"}

@router.post("/login")
def login(user_in: OAuth2PasswordRequestForm = Depends(),db:Session=Depends(get_db)):

    db_user=db.query(models.User).filter(models.User.name==user_in.username).first()

    if not db_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="user not exist" )


    if not verify_password(user_in.password, db_user.hash_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="user not exist" )

    access_token = create_access_token(
        {"sub": db_user.name}
    )

    return {"access_token":access_token, "token_type": "bearer"}

@router.get("/user/me")
def user_page(current_user: models.User = Depends(access)):
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email
    }


