import { API_BASE, apiFetch, getAppPassword } from './api';
import { useStudioStore } from '../store/useStudioStore';
import type { MediaAssetItem, PreflightReport, StorageProvider } from '../types/media';

interface PresignResponse {
  asset_id: string;
  object_key: string;
  storage_provider: StorageProvider;
  upload_url: string;
  fallback_reason: string | null;
}

interface FallbackResponse {
  asset_id: string;
  storage_provider: 'local';
  upload_url: string;
}

interface ConfirmResponse {
  status: 'confirmed' | 'failed';
  asset: Omit<MediaAssetItem, 'fallback_used' | 'fallback_reason'>;
  preflight: PreflightReport;
}

export interface UploadResult {
  status: 'confirmed' | 'failed';
  asset: MediaAssetItem;
  preflight: PreflightReport;
}

class UploadHttpError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** PUT a file with progress reporting. Rejects on network/CORS errors or non-2xx responses. */
function putFile(url: string, file: File, contentType: string, onProgress: (pct: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', url);
    xhr.setRequestHeader('Content-Type', contentType);
    const password = getAppPassword();
    if (password && url.startsWith(API_BASE)) {
      xhr.setRequestHeader('X-App-Password', password);
    }
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new UploadHttpError(`Upload failed with HTTP ${xhr.status}`, xhr.status));
    xhr.onerror = () => reject(new UploadHttpError('Network or CORS error during upload', 0));
    xhr.ontimeout = () => reject(new UploadHttpError('Upload timed out', 0));
    xhr.onabort = () => reject(new UploadHttpError('Upload aborted', 0));
    xhr.send(file);
  });
}

/**
 * Presign → PUT (R2 or Local Host) → automatic Local Host fallback on R2 failure → confirm + preflight.
 */
export async function uploadFileWithFallback(
  file: File,
  specKeys: string[],
  postId?: string,
): Promise<UploadResult> {
  const store = useStudioStore.getState();
  const contentType = file.type || 'application/octet-stream';
  store.setUploading(true);
  store.setUploadProgress(0);

  try {
    // 1. Presign
    const target = await apiFetch<PresignResponse>('/api/uploads/presign', {
      method: 'POST',
      body: JSON.stringify({
        filename: file.name,
        content_type: contentType,
        file_size_bytes: file.size,
        spec_keys: specKeys,
        post_id: postId ?? null,
      }),
    });

    let fallbackUsed = Boolean(target.fallback_reason);
    let fallbackReason = target.fallback_reason;
    if (target.fallback_reason) {
      store.setStorageNotice(`Cloudflare R2 unavailable — saving to Local Host instead. (${target.fallback_reason})`);
    }

    // 2. Upload (with mid-upload fallback for R2)
    try {
      await putFile(target.upload_url, file, contentType, store.setUploadProgress);
    } catch (err) {
      if (target.storage_provider !== 'r2') throw err;

      const fallback = await apiFetch<FallbackResponse>(
        `/api/uploads/${target.asset_id}/fallback-local`,
        { method: 'POST' },
      );
      store.setUploadProgress(0);
      await putFile(fallback.upload_url, file, contentType, store.setUploadProgress);
      fallbackUsed = true;
      fallbackReason = err instanceof Error ? err.message : 'R2 upload failed';
      store.setStorageNotice('Cloudflare R2 upload failed — automatically saved to Local Host instead.');
    }
    store.setUploadProgress(100);

    // 3. Confirm + preflight
    const confirmed = await apiFetch<ConfirmResponse>('/api/uploads/confirm', {
      method: 'POST',
      body: JSON.stringify({
        asset_id: target.asset_id,
        target_specs: specKeys.length ? specKeys : null,
      }),
    });

    const asset: MediaAssetItem = {
      ...confirmed.asset,
      fallback_used: fallbackUsed,
      fallback_reason: fallbackReason,
    };
    store.addUploadedAsset(asset);
    return { status: confirmed.status, asset, preflight: confirmed.preflight };
  } finally {
    useStudioStore.getState().setUploading(false);
  }
}
