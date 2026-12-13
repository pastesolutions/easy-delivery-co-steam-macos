// Feed length-prefixed UTF-8 shader sources to the Mac's actual Metal compiler.
#import <Metal/Metal.h>
#include <stdio.h>
int main(void) {
    @autoreleasepool {
        id<MTLDevice> device=MTLCreateSystemDefaultDevice();
        if (!device) { fprintf(stderr,"Metal device unavailable\n"); return 1; }
        uint32_t size;
        unsigned total=0;
        for (;;) {
            if (fread(&size,sizeof(size),1,stdin)!=1) return 2;
            if (!size) break;
            @autoreleasepool {
                NSMutableData *data=[NSMutableData dataWithLength:size];
                if (fread(data.mutableBytes,1,size,stdin)!=size) return 2;
                NSString *source=[[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
                NSError *error=nil;
                id<MTLLibrary> lib=source?[device newLibraryWithSource:source options:nil error:&error]:nil;
                if (!lib || !lib.functionNames.count) {
                    fprintf(stderr,"Metal #%u: %s\n",total+1,error.localizedDescription.UTF8String ?: "no functions");
                    return 3;
                }
                total++;
                if (total%100==0) fprintf(stderr,"Metal: %u OK\n",total);
            }
        }
        printf("Metal (%s): %u OK\n",device.name.UTF8String,total);
        return total?0:4;
    }
}
