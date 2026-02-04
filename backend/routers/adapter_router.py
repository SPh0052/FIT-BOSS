"""
개인화 어댑터 가중치 관리 API

사용자별 어댑터 가중치 업로드/다운로드
- POST /api/v1/adapter/upload: 어댑터 가중치 업로드
- GET /api/v1/adapter/download: 어댑터 가중치 다운로드
- GET /api/v1/adapter/status: 어댑터 상태 조회
- DELETE /api/v1/adapter/delete: 어댑터 삭제
"""
import os
import json
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel

from db.database import get_db
from routers.account_router import get_current_user
from db.models import User

router = APIRouter(prefix="/api/v1/adapter", tags=["Adapter"])
logger = logging.getLogger(__name__)

# 어댑터 저장 디렉토리 (backend/adapters/)
ADAPTERS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'adapters')


class AdapterStatusResponse(BaseModel):
    """어댑터 상태 응답"""
    user_id: int
    has_adapter: bool
    adapter_path: Optional[str] = None
    created_at: Optional[str] = None
    metrics: Optional[dict] = None


class AdapterUploadResponse(BaseModel):
    """어댑터 업로드 응답"""
    success: bool
    message: str
    adapter_path: Optional[str] = None


class AdapterDeleteResponse(BaseModel):
    """어댑터 삭제 응답"""
    success: bool
    message: str


def get_user_adapter_dir(user_id: int) -> str:
    """사용자별 어댑터 디렉토리 경로"""
    return os.path.join(ADAPTERS_DIR, f'user_{user_id}')


def get_adapter_path(user_id: int) -> str:
    """어댑터 파일 경로"""
    return os.path.join(get_user_adapter_dir(user_id), 'adapter.pth')


def get_metrics_path(user_id: int) -> str:
    """메트릭스 파일 경로"""
    return os.path.join(get_user_adapter_dir(user_id), 'metrics.json')


@router.get("/status", response_model=AdapterStatusResponse)
async def get_adapter_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    현재 사용자의 어댑터 상태 조회

    Returns:
        - has_adapter: 어댑터 존재 여부
        - created_at: 생성 시간
        - metrics: 학습 메트릭스 (에폭, 손실 등)
    """
    user_id = current_user.user_id  # type: ignore
    adapter_path = get_adapter_path(user_id)
    metrics_path = get_metrics_path(user_id)

    has_adapter = os.path.exists(adapter_path)
    created_at = None
    metrics = None

    if has_adapter:
        # 파일 생성 시간
        created_at = datetime.fromtimestamp(
            os.path.getctime(adapter_path)
        ).isoformat()

        # 메트릭스 로드
        if os.path.exists(metrics_path):
            try:
                with open(metrics_path, 'r') as f:
                    metrics = json.load(f)
            except Exception as e:
                logger.warning(f"메트릭스 로드 실패: {e}")

    return AdapterStatusResponse(
        user_id=user_id,
        has_adapter=has_adapter,
        adapter_path=adapter_path if has_adapter else None,
        created_at=created_at,
        metrics=metrics
    )


@router.post("/upload", response_model=AdapterUploadResponse)
async def upload_adapter(
    adapter_file: UploadFile = File(..., description="어댑터 가중치 파일 (.pth)"),
    metrics_file: Optional[UploadFile] = File(None, description="학습 메트릭스 파일 (.json)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    어댑터 가중치 업로드

    - adapter_file: PyTorch 어댑터 가중치 파일 (.pth)
    - metrics_file: (선택) 학습 메트릭스 JSON 파일

    기존 어댑터가 있으면 덮어씁니다.
    """
    user_id = current_user.user_id  # type: ignore

    # 파일 확장자 검증
    if not adapter_file.filename or not adapter_file.filename.endswith('.pth'):
        raise HTTPException(
            status_code=400,
            detail="어댑터 파일은 .pth 확장자여야 합니다"
        )

    # 사용자 디렉토리 생성
    user_dir = get_user_adapter_dir(user_id)
    os.makedirs(user_dir, exist_ok=True)

    # 어댑터 파일 저장
    adapter_path = get_adapter_path(user_id)
    try:
        contents = await adapter_file.read()
        with open(adapter_path, 'wb') as f:
            f.write(contents)
        logger.info(f"어댑터 업로드 완료: user_id={user_id}, size={len(contents)} bytes")
    except Exception as e:
        logger.error(f"어댑터 저장 실패: {e}")
        raise HTTPException(status_code=500, detail=f"어댑터 저장 실패: {str(e)}")

    # 메트릭스 파일 저장 (있는 경우)
    if metrics_file and metrics_file.filename:
        metrics_path = get_metrics_path(user_id)
        try:
            metrics_contents = await metrics_file.read()
            with open(metrics_path, 'wb') as f:
                f.write(metrics_contents)
        except Exception as e:
            logger.warning(f"메트릭스 저장 실패 (무시됨): {e}")

    return AdapterUploadResponse(
        success=True,
        message=f"어댑터 업로드 완료 (user_id={user_id})",
        adapter_path=adapter_path
    )


@router.get("/download")
async def download_adapter(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    현재 사용자의 어댑터 가중치 다운로드

    Returns:
        어댑터 가중치 파일 (.pth)
    """
    user_id = current_user.user_id  # type: ignore
    adapter_path = get_adapter_path(user_id)

    if not os.path.exists(adapter_path):
        raise HTTPException(
            status_code=404,
            detail=f"어댑터가 존재하지 않습니다 (user_id={user_id})"
        )

    return FileResponse(
        adapter_path,
        media_type='application/octet-stream',
        filename=f'adapter_user_{user_id}.pth'
    )


@router.get("/download/metrics")
async def download_metrics(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    현재 사용자의 어댑터 학습 메트릭스 다운로드

    Returns:
        학습 메트릭스 JSON 파일
    """
    user_id = current_user.user_id  # type: ignore
    metrics_path = get_metrics_path(user_id)

    if not os.path.exists(metrics_path):
        raise HTTPException(
            status_code=404,
            detail=f"메트릭스 파일이 존재하지 않습니다 (user_id={user_id})"
        )

    return FileResponse(
        metrics_path,
        media_type='application/json',
        filename=f'metrics_user_{user_id}.json'
    )


@router.delete("/delete", response_model=AdapterDeleteResponse)
async def delete_adapter(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    현재 사용자의 어댑터 삭제

    어댑터 가중치와 메트릭스 파일을 모두 삭제합니다.
    """
    user_id = current_user.user_id  # type: ignore
    user_dir = get_user_adapter_dir(user_id)

    if not os.path.exists(user_dir):
        raise HTTPException(
            status_code=404,
            detail=f"어댑터가 존재하지 않습니다 (user_id={user_id})"
        )

    # 파일 삭제
    deleted_files = []
    for filename in ['adapter.pth', 'metrics.json']:
        filepath = os.path.join(user_dir, filename)
        if os.path.exists(filepath):
            os.remove(filepath)
            deleted_files.append(filename)

    # 빈 디렉토리 삭제
    try:
        os.rmdir(user_dir)
    except OSError:
        pass  # 디렉토리가 비어있지 않으면 무시

    logger.info(f"어댑터 삭제 완료: user_id={user_id}, files={deleted_files}")

    return AdapterDeleteResponse(
        success=True,
        message=f"어댑터 삭제 완료: {', '.join(deleted_files)}"
    )
