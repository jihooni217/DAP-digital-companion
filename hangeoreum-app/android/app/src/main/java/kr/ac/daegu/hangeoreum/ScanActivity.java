package kr.ac.daegu.hangeoreum;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.hardware.Camera;
import android.os.Bundle;
import android.view.Gravity;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import com.google.zxing.BinaryBitmap;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

@SuppressWarnings("deprecation")
public final class ScanActivity extends Activity implements SurfaceHolder.Callback {
    private final ExecutorService decoder = Executors.newSingleThreadExecutor();
    private final AtomicBoolean reading = new AtomicBoolean();
    private TextView message;
    private SurfaceHolder holder;
    private Camera camera;
    private volatile boolean resumed, finished;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);
        Ui.insets(this, root);
        Ui ui = new Ui(this);
        message = new TextView(this);
        message.setText("컴퓨터의 QR을 화면 가운데에 맞춰 주세요.");
        ui.textSize(message, 21);
        message.setTextColor(Ui.INK);
        message.setGravity(Gravity.CENTER);
        int pad = Math.round(14 * getResources().getDisplayMetrics().density);
        message.setPadding(pad, pad, pad, pad);
        root.addView(message);
        SurfaceView preview = new SurfaceView(this);
        preview.setBackgroundColor(Color.TRANSPARENT);
        preview.getHolder().addCallback(this);
        root.addView(preview, new LinearLayout.LayoutParams(-1, 0, 1));
        Button close = ui.button("돌아가기", R.drawable.ic_back, Ui.SOFT, Ui.ACCENT, this::finish);
        close.setMinHeight(ui.height(56));
        root.addView(close);
        setContentView(root);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
        }
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] result) {
        super.onRequestPermissionsResult(request, permissions, result);
        if (request == 1 && result.length > 0 && result[0] == PackageManager.PERMISSION_GRANTED) startCamera();
        else message.setText("카메라를 허용하거나 연결 글로 이어 주세요.");
    }

    @Override protected void onResume() { super.onResume(); resumed = true; startCamera(); }
    @Override protected void onPause() { resumed = false; release(); super.onPause(); }

    @Override public void surfaceCreated(SurfaceHolder surface) { holder = surface; startCamera(); }
    @Override public void surfaceChanged(SurfaceHolder surface, int format, int width, int height) {}
    @Override public void surfaceDestroyed(SurfaceHolder surface) { holder = null; release(); }

    private void startCamera() {
        if (!resumed || finished || holder == null || camera != null
                || checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return;
        try {
            int back = -1;
            Camera.CameraInfo info = new Camera.CameraInfo();
            for (int i = 0; i < Camera.getNumberOfCameras(); i++) {
                Camera.getCameraInfo(i, info);
                if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) { back = i; break; }
            }
            if (back < 0) throw new IllegalStateException("Rear camera");
            camera = Camera.open(back);
            camera.setDisplayOrientation(info.orientation);
            Camera.Parameters params = camera.getParameters();
            Camera.Size best = params.getPreviewSize();
            List<Camera.Size> sizes = params.getSupportedPreviewSizes();
            if (sizes != null) for (Camera.Size size : sizes) {
                if (Math.abs(size.width - 1280) < Math.abs(best.width - 1280)) best = size;
            }
            params.setPreviewSize(best.width, best.height);
            List<String> modes = params.getSupportedFocusModes();
            if (modes != null && modes.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) {
                params.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            }
            camera.setParameters(params);
            Camera.Size actual = camera.getParameters().getPreviewSize();
            camera.setPreviewDisplay(holder);
            camera.setPreviewCallback((data, source) -> decode(data, actual.width, actual.height));
            camera.startPreview();
        } catch (Exception error) {
            release();
            message.setText("카메라를 열기 어려워요. 연결 글로 이어 주세요.");
        }
    }

    private void decode(byte[] data, int width, int height) {
        if (data == null || data.length < width * height || finished || !resumed
                || !reading.compareAndSet(false, true)) return;
        byte[] luminance = Arrays.copyOf(data, width * height);
        decoder.execute(() -> {
            try {
                PlanarYUVLuminanceSource pixels = new PlanarYUVLuminanceSource(
                        luminance, width, height, 0, 0, width, height, false);
                String value = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(pixels))).getText();
                Link.read(value);
                runOnUiThread(() -> {
                    if (!resumed || finished) return;
                    finished = true;
                    setResult(RESULT_OK, new Intent().putExtra("link", value));
                    finish();
                });
            } catch (ReaderException | IllegalArgumentException ignored) {
                // Keep scanning until a pairing QR is visible.
            } finally {
                reading.set(false);
            }
        });
    }

    private void release() {
        if (camera == null) return;
        try {
            camera.setPreviewCallback(null);
            camera.stopPreview();
        } catch (RuntimeException ignored) {
        } finally {
            camera.release();
            camera = null;
        }
    }

    @Override protected void onDestroy() {
        finished = true;
        decoder.shutdownNow();
        super.onDestroy();
    }
}
