
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "UTIL/string.h"
#include "query.h"
#include "json_builder.h"
#include "json_builder_ex.h"
#include "json_stringify.h"

#include "ValidationQuery.h"
#include "ASTQuery.h"

extern strong_cstr_t server_main(weak_cstr_t query_json){
    json_builder_t builder;
    json_builder_init(&builder);

    query_t query;
    strong_cstr_t error_message = NULL;
    if(!query_parse(query_json, &query, &error_message)){
        json_build_string(&builder, error_message);
        free(error_message);
        return json_builder_finalize(&builder);
    }
    
    switch(query.kind){
    case QUERY_KIND_VALIDATE:
        handle_validation_query(&query, &builder);
        break;
    case QUERY_KIND_AST:
        handle_ast_query(&query, &builder);
        break;
    default:
        json_build_string(&builder, "Query kind is missing or unrecognized");
        goto cleanup_and_finalize;
    }

cleanup_and_finalize:
    query_free(&query);
    return json_builder_finalize(&builder);
}

strong_cstr_t server_document(weak_cstr_t infrastructure, weak_cstr_t filename, weak_cstr_t code){
    query_t query;
    query_init(&query);
    query.kind = QUERY_KIND_AST;
    query.features = QUERY_FEATURE_PARTIAL_AST | QUERY_FEATURE_LOCALS;
    query.infrastructure = strclone(infrastructure);
    query.filename = strclone(filename);

    // Give the lexer a trailing newline and normalize editor line endings.
    query.code = malloc(strlen(code) + 2);
    char *out = query.code;
    for(const char *in = code; *in; in++){
        if(*in == '\r'){
            if(in[1] == '\n') in++;
            *out++ = '\n';
        } else {
            *out++ = *in;
        }
    }
    *out++ = '\n';
    *out = '\0';

    json_builder_t builder;
    json_builder_init(&builder);
    handle_ast_query(&query, &builder);
    query_free(&query);
    return json_builder_finalize(&builder);
}

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

void server_binary_stdio(void){
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
}
