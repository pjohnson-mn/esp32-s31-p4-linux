#define main server_main
#include "control.c"
#undef main
#include <assert.h>
int main(void) {
    unsigned char buf[32]={0};
    struct nlattr h={.nla_len=5,.nla_type=NL80211_STA_INFO_SIGNAL};
    memcpy(buf,&h,4);buf[4]=(uint8_t)-55;
    h=(struct nlattr){.nla_len=8,.nla_type=NL80211_STA_INFO_TX_RETRIES};
    memcpy(buf+8,&h,4);buf[12]=61;
    h=(struct nlattr){.nla_len=12,.nla_type=NL80211_STA_INFO_RX_BITRATE|NLA_F_NESTED};
    memcpy(buf+16,&h,4);
    h=(struct nlattr){.nla_len=6,.nla_type=NL80211_RATE_INFO_BITRATE};
    memcpy(buf+20,&h,4);
    uint16_t b=774;
    memcpy(buf+24,&b,2);
    attr a={buf,28};
    signal_field("test",a,NL80211_STA_INFO_SIGNAL);
    assert(strstr(json,"-55"));
    assert(number(a,NL80211_STA_INFO_TX_RETRIES)==61);
    assert(bitrate(a,NL80211_STA_INFO_RX_BITRATE)==774);
    assert(bitrate(a,NL80211_STA_INFO_TX_BITRATE)==-1);
    assert(speed(4500,4000,5000)==100);
    assert(speed(10,100,5000)==-1);
    init_metrics(); sample("127.0.0.1");
    assert(used>10);
    puts("radio attributes, deltas, nulls and snapshot OK");
    return 0;
}
