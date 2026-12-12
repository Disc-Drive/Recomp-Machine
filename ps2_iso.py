"""Android ISO9660 importer. Kept independent of Android for JVM tests."""

SOURCE = r'''package com.ps2x.runner;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.util.*;

final class Ps2Iso {
    interface Progress { void update(long bytes, long total); }
    private static final int BLOCK=2048;
    private final FileChannel input;
    private final long size;
    private final File staging;
    private final Set<Long> directories=new HashSet<>();
    private final List<Entry> entries=new ArrayList<>();
    private final ByteBuffer buffer=ByteBuffer.allocate(256*1024);
    private long total, copied, last;

    private static final class Entry {
        final File file;
        final List<long[]> parts=new ArrayList<>();
        Entry(File f) { file=f; }
    }

    Ps2Iso(FileChannel input, File staging) throws IOException {
        this.input=input;
        this.staging=staging;
        size=input.size();
        if(size<17L*BLOCK) throw new IOException("Select a complete ISO stored on this device");
    }

    static String bootName(File root, String fallback) {
        // Use the selected disc's boot path, even when the serial differs.
        File cnf=new File(root,"SYSTEM.CNF");
        if(!cnf.isFile()) return fallback;
        try(FileInputStream stream=new FileInputStream(cnf)) {
            byte[] bytes=new byte[65536];
            int used=0,n;
            while(used<bytes.length && (n=stream.read(bytes,used,bytes.length-used))>0) used+=n;
            for(String line:new String(bytes,0,used,StandardCharsets.US_ASCII).split("[\\r\\n]+")) {
                int eq=line.indexOf('=');
                if(eq<0 || !line.substring(0,eq).trim().equalsIgnoreCase("BOOT2")) continue;
                String name=line.substring(eq+1).trim().replace('\\','/')
                    .replaceFirst("(?i)^cdrom0:\\s*/*","").replaceFirst(";[0-9]+$","");
                if(name.startsWith("/") || name.indexOf('\0')>=0) return fallback;
                File dir=root;
                for(String part:name.split("/")) {
                    if(part.isEmpty() || part.equals(".") || part.equals("..")) return fallback;
                    File next=new File(dir,part);
                    if(!next.exists()) {
                        File[] matches=dir.listFiles(f -> f.getName().equalsIgnoreCase(part));
                        if(matches!=null && matches.length==1) next=matches[0];
                    }
                    dir=next;
                }
                return dir.getPath().substring(root.getPath().length()+1);
            }
        } catch(IOException ignored) {}
        return fallback;
    }

    private void read(long offset,ByteBuffer dst) throws IOException {
        if(offset<0 || offset>size-dst.remaining()) throw new IOException("Incomplete ISO");
        input.position(offset);
        while(dst.hasRemaining()) {
            if(input.read(dst)<=0) throw new IOException("Cannot read ISO data");
        }
        dst.flip();
    }

    private static long number(ByteBuffer block,int start) {
        return block.getInt(start)&0xffffffffL;
    }

    void extract(Progress progress) throws Exception {
        ByteBuffer b=ByteBuffer.allocate(BLOCK).order(ByteOrder.LITTLE_ENDIAN);
        for(int sector=16;sector<64;sector++) {
            b.clear();
            read((long)sector*BLOCK,b);
            if(!"CD001".equals(new String(b.array(),1,5,StandardCharsets.US_ASCII))) break;
            if((b.get(0)&255)==255) break;
            if(b.get(0)!=1) continue;
            if(b.getShort(128)!=BLOCK || (b.get(156)&255)<34)
                throw new IOException("Unsupported ISO layout");
            directory(staging,number(b,158)+(b.get(157)&255),number(b,166),0);
            if(total>staging.getUsableSpace())
                throw new IOException("Free at least "+((total+1048575)/1048576)+" MB for the game files");
            for(Entry entry:entries) copy(entry,progress);
            return;
        }
        throw new IOException("Select an uncompressed PS2 ISO");
    }

    private void directory(File parent,long sector,long length,int depth) throws IOException {
        if(depth>32 || !directories.add(sector) || directories.size()>10000 ||
                length>32L*1024*1024 || sector*BLOCK>size-length)
            throw new IOException("Invalid ISO directory");
        Set<String> names=new HashSet<>();
        ByteBuffer b=ByteBuffer.allocate(BLOCK).order(ByteOrder.LITTLE_ENDIAN);
        Entry pending=null;
        for(long pos=0;pos<length;pos+=BLOCK) {
            b.clear();
            b.limit((int)Math.min(BLOCK,length-pos));
            read(sector*BLOCK+pos,b);
            for(int i=0;i<b.limit();) {
                int n=b.get(i)&255;
                if(n==0) break;
                if(n<34 || i+n>b.limit()) throw new IOException("Damaged ISO directory");
                int start=i;
                i+=n;
                int count=b.get(start+32)&255;
                if(count==0 || count>n-33) throw new IOException("Invalid ISO name");
                if(count==1 && (b.get(start+33)&255)<2) continue;
                String name=new String(b.array(),start+33,count,StandardCharsets.US_ASCII)
                    .replaceFirst(";[0-9]+$","");
                if(name.isEmpty() || name.equals(".") || name.equals("..") ||
                   name.contains("/") || name.contains("\\") || name.indexOf('\0')>=0 ||
                   name.toLowerCase(Locale.ROOT).startsWith(".recomp-"))
                    throw new IOException("Invalid ISO path");
                if(depth==0 && name.equalsIgnoreCase("SYSTEM.CNF")) name="SYSTEM.CNF";
                File file=new File(parent,name);
                if(pending==null && !names.add(name.toUpperCase(Locale.ROOT)))
                    throw new IOException("Duplicate ISO file");
                long lba=number(b,start+2)+(b.get(start+1)&255);
                long bytes=number(b,start+10);
                int flags=b.get(start+25)&255;
                if(b.get(start+26)!=0 || b.get(start+27)!=0 || lba*BLOCK>size-bytes)
                    throw new IOException("Unsupported or incomplete ISO file");
                if((flags&2)!=0) {
                    if(pending!=null || !file.mkdir()) throw new IOException("Cannot create ISO directory");
                    directory(file,lba,bytes,depth+1);
                } else {
                    if(pending==null) {
                        pending=new Entry(file);
                        entries.add(pending);
                    }
                    if(!pending.file.equals(file) || entries.size()>100000 || pending.parts.size()>4096)
                        throw new IOException("Invalid ISO file layout");
                    pending.parts.add(new long[]{lba*BLOCK,bytes});
                    total+=bytes;
                    if((flags&128)==0) pending=null;
                }
            }
        }
        if(pending!=null) throw new IOException("Missing ISO file segment");
    }

    private void copy(Entry entry,Progress progress) throws IOException {
        try(FileOutputStream out=new FileOutputStream(entry.file)) {
            for(long[] part:entry.parts) {
                long offset=part[0], remaining=part[1];
                while(remaining>0) {
                    int n=(int)Math.min(remaining,buffer.capacity());
                    buffer.clear();
                    buffer.limit(n);
                    read(offset,buffer);
                    out.write(buffer.array(),0,n);
                    remaining-=n;
                    offset+=n;
                    copied+=n;
                    if(copied-last>=16L*1024*1024 || copied==total) {
                        progress.update(copied,total);
                        last=copied;
                    }
                }
            }
        }
    }
}
'''
