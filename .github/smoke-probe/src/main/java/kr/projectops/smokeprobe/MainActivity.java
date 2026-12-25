package kr.projectops.smokeprobe;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.widget.TextView;

import java.net.HttpURLConnection;
import java.net.URL;

/** One server call at start: logs SMOKE_SERVER_OK only when the server answers 200 */
public class MainActivity extends Activity {
    private static final String LOG_TAG = "SmokeProbe";
    private static final int TIMEOUT_MILLISECONDS = 10_000;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView status = new TextView(this);
        status.setText("Calling the server");
        setContentView(status);
        new Thread(this::callServer).start();
    }

    private void callServer() {
        try {
            HttpURLConnection connection = (HttpURLConnection) new URL(getString(R.string.server_url)).openConnection();
            connection.setConnectTimeout(TIMEOUT_MILLISECONDS);
            connection.setReadTimeout(TIMEOUT_MILLISECONDS);
            if (connection.getResponseCode() == HttpURLConnection.HTTP_OK) {
                Log.i(LOG_TAG, "SMOKE_SERVER_OK");
            }
        } catch (Exception error) {
            Log.w(LOG_TAG, "server call failed: " + error.getClass().getSimpleName());
        }
    }
}
