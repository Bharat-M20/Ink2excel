package com.ink2excel.app;

import java.awt.*;
import java.awt.image.BufferedImage;
import java.util.Random;

/** Artificial form with missing outer borders, a merged heading, shadow and a busy footer. */
final class SlopedForm {
    private static final int W=840, H=1280, TOP=225, STEP=46;

    static BufferedImage render(double slope) {
        BufferedImage page=new BufferedImage(W,H,BufferedImage.TYPE_INT_RGB);
        Graphics2D g=page.createGraphics();
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
        g.setColor(new Color(192,210,230));
        g.fillRect(0,0,W,H);
        g.setColor(new Color(124,75,103));
        g.setFont(new Font("SansSerif",Font.BOLD,44));
        g.drawString("DEMO WORKSHOP",120,58);
        g.setFont(new Font("SansSerif",Font.BOLD,20));
        g.drawString("Quotation and customer details",165,102);
        g.drawLine(30,70,W-30,70);
        g.drawLine(30,115,W-30,115);
        g.drawString("Reference",30,206);
        g.drawString("Date",584,206);
        g.setStroke(new BasicStroke(2));
        for (int y=0;y<20;y++) g.drawLine(0,TOP+y*STEP,W,TOP+y*STEP);
        for (int x:new int[]{80,542,644,762}) g.drawLine(x,TOP+(x==762?STEP:0),x,TOP+19*STEP);
        g.drawString("Qty",10,TOP+30);
        g.drawString("Description",235,TOP+30);
        g.drawString("Rate",564,TOP+30);
        g.drawString("Amount",695,TOP+30);
        g.setFont(new Font("SansSerif",Font.BOLD,54));
        g.drawString("FOOTER   SPONSOR   LOGO",25,1200);
        g.setColor(new Color(47,66,104));
        g.setFont(new Font("Serif",Font.ITALIC,26));
        g.drawString("New order",160,214);
        String[] items={"Cleaning","Chain","Frame","Gasket","Wheel","Oil","Pump","Cable","Bearing","Belt"};
        for (int i=0;i<items.length;i++) {
            int y=TOP+(i+3)*STEP-7;
            g.drawString(Integer.toString(i+1),19,y);
            g.drawString(items[i],105,y);
            g.drawString(Integer.toString(101+i),665,y);
        }
        g.drawString("Total",560,TOP+15*STEP-7);
        g.drawString("1055",665,TOP+15*STEP-7);
        g.dispose();

        // Vary tilt across the page and bend both axes, as on a folded sheet.
        BufferedImage result=new BufferedImage(W,H,BufferedImage.TYPE_INT_RGB);
        Random random=new Random(23);
        for (int y=0;y<H;y++) {
            double offset=10*Math.sin(.0045*y);
            int shadow=(int)(28*Math.exp(-Math.pow((y-582)/22.0,2)));
            for (int x=0;x<W;x++) {
                double bend=6*Math.sin(x*.004);
                double v=(y-slope*x-bend)/(1-.00072*slope*x);
                int sy=(int)Math.floor(v);
                int sx=Math.max(0,Math.min(W-1,(int)(x+offset*(.6-.0016*x))));
                int rgb=0;
                for (int c=0;c<=16;c+=8) {
                    int a=page.getRGB(sx,Math.max(0,Math.min(H-1,sy)))>>c&255;
                    int b=page.getRGB(sx,Math.max(0,Math.min(H-1,sy+1)))>>c&255;
                    int value=(int)(a+(b-a)*(v-sy))+random.nextInt(9)-4-shadow;
                    rgb |= Math.max(0,Math.min(255,value))<<c;
                }
                result.setRGB(x,y,rgb);
            }
        }
        return result;
    }
}
