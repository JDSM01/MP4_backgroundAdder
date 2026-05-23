import { useEffect, useState } from 'react';
import type { MattingModel, ProbeResult } from '../types';
import { buildVideo, probeVideo } from '../api';

function formatTime(seconds: number): string {
  if (!isFinite(seconds) || seconds < 0) return '00:00';
  const total = Math.floor(seconds);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
}

// RVM recommended downsample ratios (largest side -> ratio that lands ~512px).
function suggestedDownsample(width: number, height: number): number {
  const longest = Math.max(width, height);
  if (longest <= 0) return 0.25;
  return Math.min(1.0, Math.max(0.05, Math.round((512 / longest) * 100) / 100));
}

export default function Builder() {
  const [video, setVideo] = useState<File | null>(null);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [probe, setProbe] = useState<ProbeResult | null>(null);

  const [background, setBackground] = useState<File | null>(null);
  const [backgroundUrl, setBackgroundUrl] = useState<string | null>(null);

  const [mattingModel, setMattingModel] = useState<MattingModel>('mobilenetv3');
  const [downsampleRatio, setDownsampleRatio] = useState<number>(0.25);
  const [outputName, setOutputName] = useState<string>('output.mp4');

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [resultUrl, setResultUrl] = useState<string | null>(null);

  useEffect(() => () => { if (videoUrl) URL.revokeObjectURL(videoUrl); }, [videoUrl]);
  useEffect(() => () => { if (backgroundUrl) URL.revokeObjectURL(backgroundUrl); }, [backgroundUrl]);
  useEffect(() => () => { if (resultUrl) URL.revokeObjectURL(resultUrl); }, [resultUrl]);
  useEffect(() => { setResultUrl(null); }, [video, background, mattingModel, downsampleRatio]);

  const handleVideo = async (file: File | null) => {
    setError(null);
    setInfo(null);
    setProbe(null);
    if (videoUrl) URL.revokeObjectURL(videoUrl);
    if (!file) {
      setVideo(null);
      setVideoUrl(null);
      return;
    }
    setVideo(file);
    setVideoUrl(URL.createObjectURL(file));
    try {
      const result = await probeVideo(file);
      setProbe(result);
      setDownsampleRatio(suggestedDownsample(result.width, result.height));
    } catch (e) {
      setError(`Could not probe video: ${(e as Error).message}`);
    }
  };

  const handleBackground = (file: File | null) => {
    setError(null);
    if (backgroundUrl) URL.revokeObjectURL(backgroundUrl);
    if (!file) {
      setBackground(null);
      setBackgroundUrl(null);
      return;
    }
    setBackground(file);
    setBackgroundUrl(URL.createObjectURL(file));
  };

  const handleBuild = async () => {
    if (!video || !background) {
      setError('Select both a video and a background image first.');
      return;
    }
    setError(null);
    setInfo(null);
    setBusy(true);
    if (resultUrl) URL.revokeObjectURL(resultUrl);
    setResultUrl(null);
    try {
      const blob = await buildVideo(video, background, {
        mattingModel,
        downsampleRatio,
        outputName: outputName.trim() || undefined,
      });
      setResultUrl(URL.createObjectURL(blob));
      setInfo('Done. Preview and download your video below.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="card">
        <h2>1. Source video</h2>
        <div className="row">
          <input
            type="file"
            accept="video/mp4,video/quicktime,.mp4,.mov,.m4v"
            onChange={e => handleVideo(e.target.files?.[0] ?? null)}
          />
          {probe && (
            <span className="muted">
              {probe.width}×{probe.height} · {formatTime(probe.duration_seconds)}
            </span>
          )}
        </div>
        {videoUrl && (
          <div className="preview-bar" style={{ marginTop: 12 }}>
            <video src={videoUrl} controls style={{ maxHeight: 240 }} />
          </div>
        )}
      </div>

      <div className="card">
        <h2>2. Background image</h2>
        <div className="row">
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp"
            onChange={e => handleBackground(e.target.files?.[0] ?? null)}
          />
          {backgroundUrl && <img className="thumb" src={backgroundUrl} alt="background" />}
        </div>
      </div>

      <div className="card">
        <h2>3. Matting settings</h2>
        <div className="grid-2">
          <div className="field">
            <label>Model</label>
            <div className="row">
              <label className="row" style={{ gap: 6 }}>
                <input
                  type="radio" name="model" value="mobilenetv3"
                  checked={mattingModel === 'mobilenetv3'}
                  onChange={() => setMattingModel('mobilenetv3')}
                />
                Fast (MobileNetV3)
              </label>
              <label className="row" style={{ gap: 6 }}>
                <input
                  type="radio" name="model" value="resnet50"
                  checked={mattingModel === 'resnet50'}
                  onChange={() => setMattingModel('resnet50')}
                />
                Quality (ResNet50)
              </label>
            </div>
          </div>
          <div className="field">
            <label>Output filename</label>
            <input type="text" value={outputName} onChange={e => setOutputName(e.target.value)} />
          </div>
          <div className="field" style={{ gridColumn: '1 / -1' }}>
            <label>Inference resolution ({downsampleRatio.toFixed(2)})</label>
            <input
              type="range" min={0.05} max={1} step={0.05}
              value={downsampleRatio}
              onChange={e => setDownsampleRatio(Number(e.target.value))}
            />
            <span className="muted">
              Lower = faster, less detail. RVM suggests ~0.25 for 1080p, ~0.375 for 720p, 1.0 for ≤512px.
            </span>
          </div>
        </div>
        <p className="muted" style={{ marginTop: 8 }}>
          No green screen needed — RVM segments the person directly. CPU inference can be slow;
          start with Fast + auto-suggested resolution, then upgrade to Quality if edges look rough.
          The model (~14 MB for Fast, ~100+ MB for Quality) is downloaded on first use.
        </p>
      </div>

      <div className="card">
        <div className="row">
          <button className="primary" onClick={handleBuild} disabled={busy || !video || !background}>
            {busy ? 'Building…' : 'Build video'}
          </button>
          {info && <span className="info">{info}</span>}
          {error && <span className="error">{error}</span>}
        </div>
        {resultUrl && (
          <div className="preview-bar" style={{ marginTop: 12 }}>
            <video src={resultUrl} controls style={{ maxHeight: 360 }} />
            <a className="primary" href={resultUrl} download={outputName.trim() || 'output.mp4'}
               style={{ textDecoration: 'none', display: 'inline-block' }}>
              Download
            </a>
          </div>
        )}
      </div>
    </>
  );
}
