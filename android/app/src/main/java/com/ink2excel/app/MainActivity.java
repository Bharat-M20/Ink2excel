package com.ink2excel.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.text.InputFilter;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;

import android.widget.*;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import static android.view.ViewGroup.LayoutParams.MATCH_PARENT;
import static android.view.ViewGroup.LayoutParams.WRAP_CONTENT;

/** Offline capture, review and export. All image and workbook processing runs off the UI thread. */
public class MainActivity extends Activity {
    private static final int CAMERA = 1, PICK = 2, SAVE = 3;
    private static final int PAPER = 0xfff6f8f6, INK = 0xff153931, MUTED = 0xff536861,
            GREEN = 0xff006a58, MINT = 0xffd6f1eb, YELLOW = 0xffffe5a9, LINE = 0xffd6e1db;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Future<?> job;
    private LinearLayout root;
    private Bitmap photo;
    private Sheet sheet;
    private ScrollView reviewScroll;
    private HorizontalScrollView reviewColumns;
    private Uri captureUri;
    private boolean notes, saving;
    private int revision;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        root = column();
        root.setBackgroundColor(PAPER);
        WindowCompat.setDecorFitsSystemWindows(getWindow(),false);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v,insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() |
                    WindowInsetsCompat.Type.displayCutout());
            v.setPadding(bars.left+dp(18),bars.top+dp(10),bars.right+dp(18),bars.bottom+dp(12));
            return insets;
        });
        setContentView(root);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }
        if (state != null) {
            String camera = state.getString("camera");
            if (camera != null) captureUri = Uri.parse(camera);
            notes = state.getBoolean("notes");
            ArrayList<String> data = state.getStringArrayList("cells");
            if (data != null) {
                int cols = state.getInt("columns");
                sheet = new Sheet(data.size()/cols,cols);
                boolean[] flags = state.getBooleanArray("review");
                for (int i=0;i<data.size();i++) {
                    Sheet.Cell cell = sheet.rows.get(i/cols).get(i%cols);
                    cell.text = data.get(i);
                    cell.review = flags[i];
                }
                review();
                return;
            }
        }
        home();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (captureUri != null) state.putString("camera",captureUri.toString());
        state.putBoolean("notes",notes);
        if (sheet != null) {
            ArrayList<String> data = new ArrayList<>();
            boolean[] flags = new boolean[sheet.columns*sheet.rows.size()];
            for (var row : sheet.rows) for (var cell : row) {
                flags[data.size()] = cell.review;
                data.add(cell.text);
            }
            state.putStringArrayList("cells",data);
            state.putBooleanArray("review",flags);
            state.putInt("columns",sheet.columns);
        }
    }

    private int dp(int units) { return Math.round(units * getResources().getDisplayMetrics().density); }
    private LinearLayout column() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        return box;
    }
    private LinearLayout row() {
        LinearLayout box = new LinearLayout(this);
        box.setGravity(Gravity.CENTER_VERTICAL);
        return box;
    }
    private void space(LinearLayout box,int height) { box.addView(new Space(this),1,dp(height)); }
    private void grow(LinearLayout box, View v) {
        boolean vertical = box.getOrientation()==LinearLayout.VERTICAL;
        box.addView(v,new LinearLayout.LayoutParams(vertical ? MATCH_PARENT : 0,vertical ? 0 : WRAP_CONTENT,1));
    }
    private GradientDrawable rounded(int fill, int radius) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(fill);
        drawable.setCornerRadius(dp(radius));
        return drawable;
    }
    private TextView text(String value,int size,int color,boolean bold) {
        TextView v = new TextView(this);
        v.setText(value);
        v.setTextSize(size);
        v.setTextColor(color);
        if (bold) v.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        v.setLineSpacing(dp(2),1f);
        return v;
    }
    private Button button(String title, boolean primary, Runnable action) {
        Button b = new Button(this);
        b.setText(title);
        b.setAllCaps(false);
        b.setTextSize(15);
        b.setMinHeight(dp(50));
        b.setMinWidth(0);
        b.setTextColor(primary ? Color.WHITE : GREEN);
        b.setBackground(rounded(primary ? GREEN : MINT,14));
        b.setPadding(dp(10),dp(10),dp(10),dp(10));
        b.setOnClickListener(v -> action.run());
        return b;
    }
    private void header(String title, String label, Runnable action) {
        root.removeAllViews();
        reviewScroll=null;
        reviewColumns=null;
        LinearLayout bar = row();
        grow(bar,text(title,22,INK,true));
        if (action!=null) bar.addView(button(label,false,action));
        else {
            TextView tag = text("Offline",13,GREEN,true);
            tag.setBackground(rounded(MINT,14));
            tag.setPadding(dp(14),dp(7),dp(14),dp(7));
            bar.addView(tag);
        }
        root.addView(bar);
        space(root,14);
    }
    private void home() {
        sheet = null;
        photo = null;
        header("Ink2Excel",null,null);
        ScrollView scroll = new ScrollView(this);
        LinearLayout body = column();
        scroll.addView(body);
        grow(root,scroll);
        space(body,16);
        body.addView(text("From paper to\nspreadsheet",33,INK,true));
        space(body,10);
        body.addView(text("Scan handwritten English and numbers. Review the cells before you save.",16,MUTED,false));
        space(body,24);
        LinearLayout card = column();
        card.setBackground(rounded(Color.WHITE,22));
        card.setPadding(dp(18),dp(20),dp(18),dp(20));
        card.addView(text("Start a scan",19,INK,true));
        space(card,8);
        card.addView(text("Use even light and fill the frame with one page. Keep the edges straight.",15,MUTED,false));
        space(card,20);
        card.addView(button("Take a photo",true,this::capture));
        space(card,12);
        card.addView(button("Choose a photo",false,() -> launch(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType("image/*"),PICK)));
        body.addView(card);
        space(body,22);
        body.addView(text("Photos are processed on this device. No account or internet connection needed.",14,MUTED,false));
    }

    private void message(String value) { Toast.makeText(this,value,Toast.LENGTH_LONG).show(); }
    private void launch(Intent intent, int code) {
        try { startActivityForResult(intent,code); }
        catch (android.content.ActivityNotFoundException | SecurityException ex) {
            if (code == CAMERA) clearCapture();
            message(code==CAMERA ? "Camera unavailable. Choose an existing photo." : "No compatible file picker is available.");
        }
    }
    private File captureFile() { return new File(getCacheDir(),"camera/scan.jpg"); }
    private void clearCapture() {
        if (captureUri != null) {
            revokeUriPermission(captureUri,Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            captureFile().delete();
            captureUri = null;
        }
    }
    private void capture() {
        File file = captureFile();
        file.getParentFile().mkdirs();
        file.delete();
        captureUri = FileProvider.getUriForFile(this,getPackageName()+".fileprovider",file);
        Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        intent.putExtra(MediaStore.EXTRA_OUTPUT,captureUri);
        intent.setClipData(ClipData.newRawUri("photo",captureUri));
        intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        launch(intent,CAMERA);
    }
    @Override protected void onActivityResult(int code,int result,Intent data) {
        super.onActivityResult(code,result,data);
        Uri uri = code==CAMERA ? captureUri : data==null ? null : data.getData();
        if (result!=RESULT_OK || uri==null) {
            if (code==CAMERA) clearCapture();
            return;
        }
        if (code==SAVE && sheet!=null) { save(uri); return; }
        if (code!=CAMERA && code!=PICK) return;
        busy("Opening photo…");
        int id = ++revision;
        job = worker.submit(() -> {
            try {
                Bitmap loaded = Photo.read(getContentResolver(),uri);
                show(id,() -> { photo=loaded; preview(); });
            } catch (Exception | OutOfMemoryError e) {
                show(id,() -> { home(); message("Couldn’t open this image. Try a smaller JPEG or PNG."); });
            } finally {
                if (code==CAMERA) runOnUiThread(this::clearCapture);
            }
        });
    }

    private ImageView image(Bitmap content) {
        ImageView v = new ImageView(this);
        v.setImageBitmap(content);
        v.setScaleType(ImageView.ScaleType.FIT_CENTER);
        v.setBackgroundColor(Color.WHITE);
        v.setContentDescription("Source handwriting");
        return v;
    }
    private void preview() {
        header("Check photo","Rotate",() -> { photo=Photo.rotate(photo,90); preview(); });
        grow(root,image(photo));
        space(root,14);
        LinearLayout modes = row();
        grow(modes,button("Table",!notes,() -> { notes=false; preview(); }));
        modes.addView(new Space(this),dp(10),1);
        grow(modes,button("Notes",notes,() -> { notes=true; preview(); }));
        root.addView(modes);
        space(root,10);
        root.addView(text(notes ? "One Excel row per handwritten line." : "For grids or text aligned in columns.",14,MUTED,false));
        space(root,14);
        root.addView(button("Read handwriting",true,this::scan));
    }
    private ProgressBar busy(String title) {
        header("Ink2Excel",null,null);
        LinearLayout center = column();
        center.setGravity(Gravity.CENTER);
        grow(root,center);
        center.addView(text(title,20,INK,true));
        space(center,16);
        ProgressBar progress = new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        progress.setIndeterminate(true);
        center.addView(progress,MATCH_PARENT,dp(16));
        if (!saving) root.addView(button("Cancel",false,this::back));
        return progress;
    }
    private void show(int id,Runnable action) {
        runOnUiThread(() -> {
            if (id==revision && !isFinishing() && !isDestroyed()) { job=null; action.run(); }
        });
    }
    private byte[] asset(String name) throws IOException {
        try (InputStream in=getAssets().open(name); ByteArrayOutputStream out=new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int n;
            while ((n=in.read(buf))!=-1) out.write(buf,0,n);
            return out.toByteArray();
        }
    }
    private void scan() {
        ProgressBar bar = busy("Reading handwriting…");
        int id = ++revision;
        Bitmap original = photo;
        boolean lines = notes;
        job = worker.submit(() -> {
            try (LineReader reader=new LineReader(asset("english.onnx"),
                    new String(asset("alphabet.txt"),StandardCharsets.UTF_8),
                    new String(asset("words.txt"),StandardCharsets.UTF_8))) {
                PageScanner page = Photo.scanner(original);
                double angle = !lines && page.hasForm() ? 0 : page.skew();
                Bitmap aligned = angle==0 ? original : Photo.rotate(original,(float)-angle);
                if (aligned!=original) page=Photo.scanner(aligned);
                Sheet result = page.scan(reader,lines,(n,total) -> runOnUiThread(() -> {
                    if (id!=revision) return;
                    bar.setIndeterminate(false);
                    bar.setMax(total);
                    bar.setProgress(n);
                }));
                show(id,() -> { photo=aligned; sheet=result; review(); });
            } catch (Exception | OutOfMemoryError | LinkageError e) {
                show(id,() -> {
                    preview();
                    new AlertDialog.Builder(this).setTitle("Couldn’t read this photo")
                        .setMessage(e instanceof IllegalArgumentException ? e.getMessage() :
                            "Try a smaller photo with clear handwriting and one table at a time.")
                        .setPositiveButton("OK",null).show();
                });
            }
        });
    }

    // Give narrow numeric columns less space so the amount stays visible
    // beside the description on a phone. Large tables can still scroll.
    private int[] columnWidths() {
        int[] widths=new int[sheet.columns];
        int available=root.getWidth()-root.getPaddingLeft()-root.getPaddingRight()-dp(42);
        if (available<=0) available=dp(290);
        android.text.TextPaint paint=box("",LINE).getPaint();
        int longest=0, used=0;
        for (int c=0;c<sheet.columns;c++) {
            int width=dp(48);
            for (var row:sheet.rows) {
                int measured=(int)Math.ceil(paint.measureText(row.get(c).text))+dp(16);
                width=Math.max(width,Math.min(dp(134),measured));
            }
            widths[c]=width;
            if (width>widths[longest]) longest=c;
            used+=width;
        }
        if (used<available) widths[longest]+=available-used;
        else widths[longest]-=Math.min(used-available,Math.max(0,widths[longest]-dp(104)));
        return widths;
    }

    private void review() {
        header("Review sheet","New scan",() -> discard(this::home));
        int uncertain=0;
        for (var row: sheet.rows) for (var cell:row) if (cell.review) uncertain++;
        root.addView(text(sheet.rows.size()+" rows  ·  "+sheet.columns+" column"+(sheet.columns==1?"":"s")
                +"  ·  "+uncertain+" to check",15,GREEN,true));
        space(root,6);
        String check=notes ? "" : sheet.checkTotal();
        if (!check.isEmpty()) root.addView(text(check,14,
                check.startsWith("Check") ? Color.rgb(150,66,0) : GREEN,true));
        root.addView(text("Tap a cell to edit it. Check yellow cells and all amounts.",14,MUTED,false));
        space(root,12);
        ScrollView vertical = new ScrollView(this);
        reviewScroll = vertical;
        HorizontalScrollView horizontal = new HorizontalScrollView(this);
        reviewColumns = horizontal;
        LinearLayout grid=column();
        horizontal.addView(grid);
        vertical.addView(horizontal);
        grow(root,vertical);
        LinearLayout labels=row();
        labels.addView(box("",LINE),dp(42),dp(36));
        int[] widths=columnWidths();
        for (int c=0;c<sheet.columns;c++) labels.addView(box(Workbook.column(c),LINE),widths[c],dp(36));
        grid.addView(labels);
        for (int r=0;r<sheet.rows.size();r++) {
            LinearLayout line=row();
            line.addView(box(String.valueOf(r+1),LINE),dp(42),dp(54));
            for (int c=0;c<sheet.columns;c++) {
                Sheet.Cell cell=sheet.rows.get(r).get(c);
                int fill = cell.review ? YELLOW : r==0 && !notes ? MINT : Color.WHITE;
                TextView v=box(cell.text,fill);
                String ref=Workbook.column(c)+(r+1);
                v.setContentDescription(ref+" "+cell.text+(cell.review ? ", needs review" : ""));
                v.setOnClickListener(view -> edit(ref,cell));
                line.addView(v,widths[c],dp(54));
            }
            grid.addView(line);
        }
        space(root,10);
        LinearLayout controls=row();
        if (photo!=null) {
            grow(controls,button("Photo",false,() -> new AlertDialog.Builder(this)
                    .setView(image(photo)).setPositiveButton("Close",null).show()));
            controls.addView(new Space(this),dp(8),1);
        }
        grow(controls,button("+ Row",false,() -> {
            if ((sheet.rows.size()+1)*sheet.columns<=Sheet.MAX_CELLS) { sheet.addRow(); review(); }
            else message("Sheet limit reached.");
        }));
        controls.addView(new Space(this),dp(8),1);
        grow(controls,button("+ Column",false,() -> {
            if (sheet.rows.size()*(sheet.columns+1)<=Sheet.MAX_CELLS) { sheet.addColumn(); review(); }
            else message("Sheet limit reached.");
        }));
        root.addView(controls);
        space(root,10);
        root.addView(button("Save Excel file",true,() -> {
            String stamp = new SimpleDateFormat("yyyyMMdd_HHmmss",Locale.ROOT).format(new Date());
            launch(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(Workbook.MIME).putExtra(Intent.EXTRA_TITLE,"Ink2Excel_"+stamp+".xlsx"),SAVE);
        }));
    }

    private TextView box(String value,int color) {
        TextView v=text(value,15,INK,false);
        GradientDrawable border=rounded(color,0);
        border.setStroke(1,LINE);
        v.setBackground(border);
        v.setPadding(dp(6),dp(2),dp(6),dp(2));
        v.setMaxLines(2);
        v.setEllipsize(TextUtils.TruncateAt.END);
        v.setGravity(Gravity.CENTER);
        return v;
    }
    private void edit(String ref,Sheet.Cell cell) {
        LinearLayout panel=column();
        panel.setPadding(dp(20),dp(12),dp(20),0);
        if (photo!=null && cell.width>0) {
            panel.addView(image(Bitmap.createBitmap(photo,cell.x,cell.y,cell.width,cell.height)),
                    MATCH_PARENT,dp(94));
        }
        EditText field=new EditText(this);
        field.setText(cell.text);
        field.setHint("Cell value");
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(500)});
        field.setSelection(field.length());
        panel.addView(field);
        if (photo!=null && cell.width>0) {
            Bitmap source=photo;
            Button digits=button("Try as whole number",false,() -> {});
            TextView hint=text("For separated digits only. Check the result before using it.",13,MUTED,false);
            digits.setOnClickListener(v -> {
                digits.setEnabled(false);
                digits.setText("Checking digits…");
                worker.submit(() -> {
                    String result;
                    try {
                        int[] pixels=new int[cell.width*cell.height];
                        source.getPixels(pixels,0,cell.width,cell.x,cell.y,cell.width,cell.height);
                        result=DigitReader.read(asset("digits.onnx"),pixels,cell.width,cell.height);
                    } catch (Exception | LinkageError e) {
                        result="";
                    }
                    String value=result;
                    runOnUiThread(() -> {
                        if (!digits.isAttachedToWindow()) return;
                        if (value.isEmpty()) digits.setText("No clear digit match");
                        else {
                            digits.setEnabled(true);
                            digits.setText("Use "+value);
                            digits.setOnClickListener(view -> { field.setText(value); field.setSelection(value.length()); });
                        }
                    });
                });
            });
            panel.addView(digits);
            space(panel,6);
            panel.addView(hint);
        }
        AlertDialog d = new AlertDialog.Builder(this).setTitle("Edit "+ref).setView(panel)
                .setNegativeButton("Cancel",null).setPositiveButton("Confirm",(dialog,which) -> {
                    cell.text=field.getText().toString().trim();
                    cell.review=false;
                    int y=reviewScroll.getScrollY(), x=reviewColumns.getScrollX();
                    review();
                    ScrollView rows=reviewScroll;
                    HorizontalScrollView columns=reviewColumns;
                    rows.post(() -> { rows.scrollTo(0,y); columns.scrollTo(x,0); });
                }).create();
        d.show();
    }
    private void save(Uri uri) {
        saving=true;
        busy("Saving workbook…");
        int id=++revision;
        job=worker.submit(() -> {
            try (OutputStream out=getContentResolver().openOutputStream(uri,"wt")) {
                if (out==null) throw new IOException("No output stream");
                Workbook.write(out,sheet,notes);
            } catch (Exception e) {
                show(id,() -> {
                    saving=false;
                    review();
                    message("Couldn’t save. Check free space or pick another folder.");
                });
                return;
            }
            show(id,() -> {
                saving=false;
                review();
                new AlertDialog.Builder(this).setTitle("Workbook saved")
                        .setMessage("Your Excel file is ready.")
                        .setNegativeButton("Done",null)
                        .setNeutralButton("Share",(d,w) -> {
                            Intent send=new Intent(Intent.ACTION_SEND).setType(Workbook.MIME)
                                    .putExtra(Intent.EXTRA_STREAM,uri);
                            send.setClipData(ClipData.newRawUri("workbook",uri));
                            send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                            launch(Intent.createChooser(send,"Share workbook"),4);
                        })
                        .setPositiveButton("Open",(d,w) -> {
                            Intent open=new Intent(Intent.ACTION_VIEW).setDataAndType(uri,Workbook.MIME)
                                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                            try { startActivity(open); }
                            catch (android.content.ActivityNotFoundException | SecurityException e) {
                                message("Install a spreadsheet viewer to open .xlsx files.");
                            }
                        }).show();
            });
        });
    }
    private void discard(Runnable next) {
        new AlertDialog.Builder(this).setTitle("Leave this sheet?")
                .setMessage("Changes since your last save will be lost.")
                .setNegativeButton("Stay",null).setPositiveButton("Leave",(d,w) -> {
                    sheet=null; next.run();
                }).show();
    }
    private void back() {
        if (saving) return;
        if (job!=null) {
            revision++;
            job.cancel(true);
            job=null;
            if (photo==null) home(); else preview();
        } else if (sheet!=null) {
            discard(() -> { if (photo==null) home(); else preview(); });
        } else if (photo!=null) home();
        else finish();
    }
    @Override public void onBackPressed() { back(); }
    @Override protected void onDestroy() {
        revision++;
        if (saving) worker.shutdown(); else worker.shutdownNow();
        super.onDestroy();
    }
}
