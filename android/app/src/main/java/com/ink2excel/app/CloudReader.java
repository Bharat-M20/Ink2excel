package com.ink2excel.app;

import android.graphics.Bitmap;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.URL;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Set;
import javax.net.ssl.HttpsURLConnection;

/** One in-memory connection profile. The client only receives a private gateway token. */
final class CloudReader {
    interface Transport {
        HttpsURLConnection open(URL url) throws IOException;
    }
    static final Transport HTTPS=url -> (HttpsURLConnection)url.openConnection();
    final String origin;
    private final String token;
    private final Transport transport;
    private volatile HttpsURLConnection active;
    private volatile boolean cancelled;
    private final ArrayList<String> enabled=new ArrayList<>();

    CloudReader(String server,String access,Transport transport) {
        URI uri=URI.create(server.trim());
        if (!"https".equals(uri.getScheme()) || uri.getHost()==null ||
                uri.getRawUserInfo()!=null || uri.getRawQuery()!=null || uri.getRawFragment()!=null ||
                uri.getPort()>65535 || uri.getPort()==0 ||
                !("".equals(uri.getPath()) || "/".equals(uri.getRawPath())) ||
                !access.matches("[a-f0-9]{64}")) throw new IllegalArgumentException();
        origin="https://"+uri.getRawAuthority();
        this.token=access;
        this.transport=transport;
    }

    static String name(String provider) {
        if ("openai".equals(provider)) return "OpenAI";
        if ("gemini".equals(provider)) return "Google Gemini";
        throw new IllegalArgumentException();
    }

    String[] providers() throws Exception {
        JSONArray list=request("/v1/providers",null).getJSONArray("providers");
        enabled.clear();
        for (int i=0;i<list.length();i++) {
            String value=list.getString(i);
            name(value);
            if (!enabled.contains(value)) enabled.add(value);
        }
        return enabled.toArray(new String[0]);
    }

    Sheet scan(String provider,Bitmap image,boolean notes) throws Exception {
        if (!enabled.contains(provider)) throw new IllegalArgumentException();
        // Re-encode just the displayed pixels, without the original file or EXIF data.
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        if (!image.compress(Bitmap.CompressFormat.JPEG,94,bytes) || bytes.size()>4*1024*1024)
            throw new IOException("Crop to a smaller image.");
        return parse(request("/v1/scan/"+provider+(notes?"/notes":"/table"),bytes),notes);
    }

    boolean cancelled() { return cancelled; }

    void cancel() {
        cancelled=true;
        HttpsURLConnection connection=active;
        if (connection!=null) connection.disconnect();
    }

    private void checkCancelled() throws InterruptedException {
        if (cancelled || Thread.currentThread().isInterrupted()) throw new InterruptedException();
    }

    static final class Failure extends IOException {
        final int status;
        Failure(int status) { this.status=status; }
    }

    private JSONObject request(String path,ByteArrayOutputStream jpeg) throws Exception {
        checkCancelled();
        HttpsURLConnection connection=transport.open(new URL(origin+path));
        active=connection;
        try {
            checkCancelled();
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setConnectTimeout(15000);
            connection.setReadTimeout(80000);
            connection.setRequestProperty("Authorization","Bearer "+token);
            connection.setRequestProperty("Accept","application/json");
            if (jpeg!=null) {
                connection.setRequestMethod("POST");
                connection.setRequestProperty("Content-Type","image/jpeg");
                connection.setDoOutput(true);
                connection.setFixedLengthStreamingMode(jpeg.size());
                checkCancelled();
                try (OutputStream stream=connection.getOutputStream()) {
                    checkCancelled();
                    jpeg.writeTo(stream);
                }
            }
            int status=connection.getResponseCode();
            if (status!=200) throw new Failure(status);
            try (InputStream in=connection.getInputStream()) {
                ByteArrayOutputStream out=new ByteArrayOutputStream();
                byte[] buf=new byte[8192];
                int n;
                while ((n=in.read(buf))!=-1) {
                    checkCancelled();
                    if (out.size()+n>512*1024) throw new IOException();
                    out.write(buf,0,n);
                }
                return new JSONObject(out.toString("UTF-8"));
            }
        } finally {
            active=null;
            connection.disconnect();
        }
    }

    static Sheet parse(JSONObject data,boolean notes) throws JSONException {
        JSONArray rows=data.getJSONArray("rows"), uncertain=data.getJSONArray("uncertain");
        if (rows.length()<1 || rows.length()>Sheet.MAX_CELLS || uncertain.length()>Sheet.MAX_CELLS)
            throw new JSONException("Invalid sheet");
        int width=rows.getJSONArray(0).length();
        if (notes && width!=1) throw new JSONException("Invalid notes");
        Sheet result=new Sheet(rows.length(),width);
        Set<String> flags=new HashSet<>();
        for (int i=0;i<uncertain.length();i++) flags.add(uncertain.getString(i));
        int length=0;
        for (int r=0;r<rows.length();r++) {
            JSONArray row=rows.getJSONArray(r);
            if (row.length()!=width) throw new JSONException("Missing columns");
            for (int c=0;c<width;c++) {
                if (!(row.get(c) instanceof String s) || s.length()>500 ||
                        s.matches("(?s).*[\\x00-\\x1f\\uFFFE\\uFFFF].*"))
                    throw new JSONException("Invalid entry");
                Sheet.Cell cell=result.rows.get(r).get(c);
                cell.text=s.trim();
                length+=cell.text.length();
                cell.review=flags.remove(Workbook.column(c)+(r+1)) || cell.text.matches(".*[0-9].*");
            }
        }
        if (length==0 || length>50000 || !flags.isEmpty()) throw new JSONException("Invalid output");
        return result;
    }

    // Never mix two grids or replace a financial value on the basis of a total.
    // Only attach local crops to corresponding cells when the layout agrees.
    static boolean compare(Sheet cloud,Sheet local,boolean notes) {
        boolean aligned=local!=null && local.columns==cloud.columns && local.rows.size()==cloud.rows.size();
        if (aligned && !notes) {
            for (int c=0;c<cloud.columns;c++) {
                if (!cloud.rows.get(0).get(c).text.equalsIgnoreCase(local.rows.get(0).get(c).text))
                    aligned=false;
            }
        }
        for (int r=0;r<cloud.rows.size();r++) for (int c=0;c<cloud.columns;c++) {
            Sheet.Cell cell=cloud.rows.get(r).get(c);
            if (!aligned) { cell.review=true; continue; }
            Sheet.Cell other=local.rows.get(r).get(c);
            cell.x=other.x; cell.y=other.y;
            cell.width=other.width; cell.height=other.height;
            if (!cell.text.equals(other.text)) {
                cell.review=true;
                cell.offlineText=other.text;
            }
            if (other.review) cell.review=true;
        }
        return aligned;
    }
}
