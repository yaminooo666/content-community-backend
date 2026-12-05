
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session,joinedload
from security import access
from database import get_db
from fastapi.security import OAuth2PasswordRequestForm
from typing import List
import models, schemas
from sqlalchemy import or_,func,DateTime
from datetime import datetime
from google import genai
from config import settings
from google.genai import types
import logging
from sqlalchemy.exc import SQLAlchemyError


router = APIRouter(
    prefix="/posts",      
    tags=['Posts']        
)
logger = logging.getLogger(__name__)


def generate_summary(title:str,content:str) ->str | None:
    if not settings.gemini_summary_enabled:
        return None

    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        logger.warning("Gemini summary is enabled but the API key is missing")
        return None

    fallback = f"{title} {content}".strip()[:80] or None
    prompt = (
        "请根据标题和正文生成一段 80 字以内的中文摘要。"
        "只概括原文信息，只返回摘要正文。\n\n"
        f"标题：{title}\n正文：{content}"
    )
    http_options = types.HttpOptions(timeout=settings.gemini_timeout_ms)

    try:
        with genai.Client(api_key=api_key, http_options=http_options) as client:
            response = client.models.generate_content(
                model="gemini-3-flash-preview",
                contents=prompt,
            )
        text = (response.text or "").strip()
    except Exception as exc:
        logger.warning("Gemini summary failed: %s", type(exc).__name__)
        return fallback

    if 1 <= len(text) <= 80:
        return text

    return fallback


@router.post("/",response_model=schemas.PostOut)
def post_page(
    post_context:schemas.CreatePost,
    current_user:models.User=Depends(access),
    db:Session=Depends(get_db)):

    owner_id=current_user.id

    title = post_context.title.strip()
    content = post_context.content.strip()

    if not title:
        raise HTTPException(status_code=400, detail="title cannot be empty")
    if not content:
        raise HTTPException(status_code=400, detail="content cannot be empty")

    category_id = post_context.category_id
    if category_id is not None and db.get(models.Category, category_id) is None:
        raise HTTPException(status_code=404, detail="category not exist")

        
    current_post=models.Post(owner_id=owner_id,
                title=title,
                content=content,
                category_id=post_context.category_id
                )

    
    current_post.ai_summary=generate_summary(current_post.title,current_post.content)

    db.add(current_post)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(current_post)

    return current_post


@router.post("/categories",response_model=schemas.CategoryOut)
def create_category(name:str,
    db:Session=Depends(get_db),
    user: models.User = Depends(access)):
    
    new_category=models.Category(name=name)
    db.add(new_category)
    db.commit()
    db.refresh(new_category)

    return new_category


@router.get("/me",response_model=List[schemas.PostOut])
def get_my_posts(current_user: models.User = Depends(access)):
   
    return current_user.posts


def _posts_with_votes(db: Session):
    vote_count = (
        db.query(
            models.Vote.post_id,
            func.count(models.Vote.post_id).label("votes"),
        )
        .group_by(models.Vote.post_id)
        .subquery()
    )

    return (
        db.query(
            models.Post,
            func.coalesce(vote_count.c.votes,0).label("votes"),
        )
        .select_from(models.Post)
        .outerjoin(vote_count,models.Post.id == vote_count.c.post_id)
        .options(joinedload(models.Post.category))
    )





@router.get("/{post_id}",response_model=schemas.PostOutWithVotes)
def get_post(
    post_id:int,
    db:Session=Depends(get_db)
):
    current_post = (
        _posts_with_votes(db)
        .filter(models.Post.id == post_id)
        .first()
    )

    if current_post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="post not exist" )

    return {"post":current_post[0],"votes":current_post[1]}



@router.delete("/{post_id}")
def delete_post(
    post_id:int,
    db:Session=Depends(get_db),
    current_user:models.User=Depends(access)
):
    post_to_delete=db.query(models.Post).filter(models.Post.id==post_id).first()

    if not post_to_delete:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="post not exist" )

    if post_to_delete.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="you don't have permission" )

    db.delete(post_to_delete)
    db.commit()

    return {"message": f"ID为 {post_id} 的日记已成功清理门户！"}


@router.patch("/{post_id}",response_model=schemas.PostOut)
def update_post(
    update_data:schemas.UpdatePost,
    post_id:int,
    db:Session=Depends(get_db),
    current_user:models.User=Depends(access)
):
    post_to_update=db.query(models.Post).filter(post_id==models.Post.id).first()

    if not post_to_update:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="post not exist" )

    if current_user.id != post_to_update.owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="you don't have permission" )

    original_title = post_to_update.title
    original_content = post_to_update.content

    if update_data.title is not None:
        if update_data.title.strip():
            post_to_update.title=update_data.title.strip()
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="title cannot be empty" )

    if update_data.content is not None:
        if update_data.content.strip():
            post_to_update.content=update_data.content.strip()
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="content cannot be empty" )

    if "category_id" in update_data.model_fields_set:
        category_id = update_data.category_id
        if category_id is not None and db.get(models.Category, category_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="category not exist",
            )
        post_to_update.category_id = category_id

    if post_to_update.title != original_title or post_to_update.content != original_content:
        post_to_update.ai_summary = generate_summary(post_to_update.title, post_to_update.content)

    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    db.refresh(post_to_update)

    return post_to_update




@router.get("/",response_model=schemas.PostListOut)
def get_posts(
    db:Session=Depends(get_db),
    limit:int=10,skip:int=0,
    search:str="",
    author: str = ""):

    search = search.strip()
    author = author.strip()

    if limit<=0 or limit>50:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="limit must be between 1 and 50" )

    if skip<0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="skip cannot be negative" )

    query = _posts_with_votes(db).join(
        models.User,
        models.Post.owner_id == models.User.id,
    )
    if search:
        query=query.filter(or_(models.Post.title.icontains(search),models.Post.content.icontains(search)))

    if author:
        query=query.filter(models.User.name.icontains(author))

    all_post=query.order_by(models.Post.id.desc()).limit(limit).offset(skip).all()

    items=[{"post": row[0], "votes": row[1] } for row in all_post]


    total_query=db.query(models.Post).join(models.User)
    if search:
        total_query=total_query.filter(or_(models.Post.title.icontains(search),models.Post.content.icontains(search)))

    if author:
        total_query=total_query.filter(models.User.name.icontains(author))

    total=total_query.count()

    return {
        "items":items,
        "limit":limit,
        "skip":skip,
        "total":total
    }


