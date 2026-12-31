package com.ink2excel.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.pdf.PdfDocument;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.print.PageRange;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintDocumentInfo;
import android.print.pdf.PrintedPdfDocument;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** A snapshot for Android's print dialog. Wrap long lines and break only between lines. */
final class TextPrintAdapter extends PrintDocumentAdapter {
    private final Context context;
    private final String text;
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private PrintAttributes attributes;
    private StaticLayout layout;
    private final List<Integer> starts=new ArrayList<>();

    TextPrintAdapter(Context context, String text) {
        this.context=context;
        this.text=text;
    }

    @Override public void onLayout(PrintAttributes old,PrintAttributes next,CancellationSignal cancel,
                                   LayoutResultCallback callback,Bundle extras) {
        if (cancel.isCanceled()) { callback.onLayoutCancelled(); return; }
        PrintedPdfDocument document=new PrintedPdfDocument(context,next);
        try {
            attributes=next;
            if (paginate(document)==0) { callback.onLayoutFailed("Choose larger paper."); return; }
            if (cancel.isCanceled()) { callback.onLayoutCancelled(); return; }
            callback.onLayoutFinished(new PrintDocumentInfo.Builder("Ink2Excel.pdf")
                    .setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT)
                    .setPageCount(starts.size()).build(),!next.equals(old));
        } catch (RuntimeException e) {
            callback.onLayoutFailed("Couldn’t prepare this page size.");
        } finally { document.close(); }
    }

    @Override public void onWrite(PageRange[] ranges,ParcelFileDescriptor destination,
                                  CancellationSignal cancel,WriteResultCallback callback) {
        io.execute(() -> {
            List<PageRange> written;
            PrintedPdfDocument document=new PrintedPdfDocument(context,attributes);
            try (var out=new ParcelFileDescriptor.AutoCloseOutputStream(destination)) {
                written=pagesToPrint(ranges);
                for (PageRange range:written) {
                    if (cancel.isCanceled()) { callback.onWriteCancelled(); return; }
                    int index=range.getStart();
                    PdfDocument.Page page=document.startPage(index);
                    try { drawPage(page.getCanvas(),index); }
                    finally { document.finishPage(page); }
                }
                if (cancel.isCanceled()) { callback.onWriteCancelled(); return; }
                document.writeTo(out);
            } catch (IOException | RuntimeException e) {
                if (cancel.isCanceled()) callback.onWriteCancelled();
                else callback.onWriteFailed("Couldn’t print this text.");
                return;
            } finally { document.close(); }
            if (cancel.isCanceled()) callback.onWriteCancelled();
            else callback.onWriteFinished(written.toArray(new PageRange[0]));
        });
    }

    int paginate(PrintedPdfDocument document) {
        int width=document.getPageContentRect().width(), height=document.getPageContentRect().height();
        if (width<36 || height<36) return 0;
        TextPaint pen=new TextPaint(TextPaint.ANTI_ALIAS_FLAG);
        pen.setTypeface(Typeface.MONOSPACE);
        pen.setColor(Color.BLACK);
        pen.setTextSize(11);
        layout=StaticLayout.Builder.obtain(text,0,text.length(),pen,width)
                .setAlignment(Layout.Alignment.ALIGN_NORMAL).setIncludePad(false)
                .setLineSpacing(3,1).build();
        starts.clear();
        starts.add(0);
        int top=0;
        for (int i=1;i<layout.getLineCount();i++) {
            if (layout.getLineBottom(i)-top>height) {
                top=layout.getLineTop(i);
                starts.add(top);
            }
        }
        return starts.size();
    }

    List<PageRange> pagesToPrint(PageRange[] ranges) {
        List<PageRange> selected=new ArrayList<>();
        for (int i=0;i<starts.size();i++) {
            for (PageRange range:ranges) {
                if (range.getStart()<=i && i<=range.getEnd()) {
                    selected.add(new PageRange(i,i));
                    break;
                }
            }
        }
        return selected;
    }

    void drawPage(Canvas canvas,int index) {
        int top=starts.get(index);
        int end=index+1<starts.size() ? starts.get(index+1) : layout.getHeight();
        int saved=canvas.save();
        try {
            canvas.clipRect(0,0,layout.getWidth(),end-top);
            canvas.translate(0,-top);
            layout.draw(canvas);
        } finally { canvas.restoreToCount(saved); }
    }

    @Override public void onFinish() { io.shutdown(); }
}
