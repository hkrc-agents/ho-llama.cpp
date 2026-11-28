"""Apply the maintained request-lifetime admission hook to a pinned server tree."""
from pathlib import Path
import shutil


def prepare(source, adapter):
    source,adapter=Path(source),Path(adapter)
    header=source/'tools/server/server-http.h';cpp=source/'tools/server/server-http.cpp'
    text=header.read_text();marker='    std::shared_ptr<void> harmony_admission;'
    if marker not in text:
        anchor='    std::string body;\n'
        start=text.index('struct server_http_req {');before=text[:start];after=text[start:]
        if after.count(anchor)!=1:raise ValueError('Unknown server request layout')
        after=after.replace(anchor,anchor+'#ifdef __OHOS__\n'+marker+'\n#endif\n',1);text=before+after
        # The added aggregate field must be trailing, preserving existing initializers.
        text=text.replace('#ifdef __OHOS__\n'+marker+'\n#endif\n','')
        anchor='    const std::function<bool()> & should_stop;'
        if text.count(anchor)!=1:raise ValueError('Unknown server cancellation contract')
        text=text.replace(anchor,anchor+'\n#ifdef __OHOS__\n'+marker+'\n#endif');header.write_text(text)
    text=cpp.read_text()
    if '#include "../../harmonyos/inference_admission.h"' not in text:
        text='#ifdef __OHOS__\n#include "../../harmonyos/inference_admission.h"\n#endif\n'+text
    start=text.index('void server_http_context::post(');end=text.index('\nvoid server_http_context::',start+10)
    body=text[start:end]
    if 'harmony_admission::lease::acquire' not in body:
        body=body.replace('auto callback = [handler]', 'auto callback = [handler, path]')
        anchor='        server_http_res_ptr response = handler(*request);'
        if body.count(anchor)!=1:raise ValueError('Unknown server handler lifetime')
        hook='''#ifdef __OHOS__
        try {
            request->harmony_admission = harmony_admission::lease::acquire(path, req.is_connection_closed);
        } catch (const std::exception & error) {
            res.status = 503;
            res.set_content(safe_json_to_str(json{{"error", error.what()}}), "application/json");
            return;
        }
#endif
'''
        body=body.replace(anchor,hook+anchor);text=text[:start]+body+text[end:]
    cpp.write_text(text)
    destination=source/'harmonyos/inference_admission.h'
    destination.parent.mkdir(parents=True,exist_ok=True)
    if (adapter/'inference_admission.h').resolve()!=destination.resolve():
        shutil.copyfile(adapter/'inference_admission.h',destination)
