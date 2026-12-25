#include <stddef.h>
#include <stdint.h>

static int read_hex_quad(const unsigned char *hex){
    int value = 0;
    for(size_t i = 0; i < 4; i++){
        unsigned char byte = hex[i];
        int digit;
        if(byte >= '0' && byte <= '9'){
            digit = byte - '0';
        } else if(byte >= 'a' && byte <= 'f'){
            digit = byte - 'a' + 10;
        } else if(byte >= 'A' && byte <= 'F'){
            digit = byte - 'A' + 10;
        } else {
            return -1;
        }
        value = value * 16 + digit;
    }
    return value;
}

static unsigned char *append_utf8(unsigned char *out, uint32_t codepoint){
    if(codepoint < 0x80){
        *out++ = codepoint;
    } else if(codepoint < 0x800){
        *out++ = 0xC0 | (codepoint >> 6);
        *out++ = 0x80 | (codepoint & 0x3F);
    } else if(codepoint < 0x10000){
        *out++ = 0xE0 | (codepoint >> 12);
        *out++ = 0x80 | ((codepoint >> 6) & 0x3F);
        *out++ = 0x80 | (codepoint & 0x3F);
    } else {
        *out++ = 0xF0 | (codepoint >> 18);
        *out++ = 0x80 | ((codepoint >> 12) & 0x3F);
        *out++ = 0x80 | ((codepoint >> 6) & 0x3F);
        *out++ = 0x80 | (codepoint & 0x3F);
    }
    return out;
}

// Adept 2.8's JSON parser handles the short escapes but not Unicode escapes.
size_t server_decode_json_unicode(unsigned char *buffer, size_t length){
    const unsigned char *in = buffer;
    const unsigned char *end = buffer + length;
    unsigned char *out = buffer;
    int in_string = 0;

    while(in < end){
        unsigned char byte = *in++;
        if(byte == '"') in_string = !in_string;
        if(!in_string || byte != '\\' || in == end){
            *out++ = !in_string && byte == '\r' ? ' ' : byte;
            continue;
        }

        if(*in != 'u'){
            *out++ = byte;
            *out++ = *in++;
            continue;
        }

        if(end - in < 5) return 0;
        int codepoint = read_hex_quad(in + 1);
        if(codepoint < 0) return 0;
        in += 5;
        if(codepoint >= 0xD800 && codepoint <= 0xDBFF){
            if(end - in < 6 || in[0] != '\\' || in[1] != 'u') return 0;
            int low = read_hex_quad(in + 2);
            if(low < 0xDC00 || low > 0xDFFF) return 0;
            codepoint = 0x10000 + ((codepoint - 0xD800) << 10) + (low - 0xDC00);
            in += 6;
        } else if(codepoint >= 0xDC00 && codepoint <= 0xDFFF){
            return 0;
        }

        if(codepoint == '"' || codepoint == '\\') *out++ = '\\';
        out = append_utf8(out, codepoint);
    }
    *out = '\0';
    return out - buffer;
}
