/* Small, read-only nl80211 client for a single managed interface. */
#include <linux/genetlink.h>
#include <linux/nl80211.h>
#include <net/if.h>

typedef struct { const unsigned char *p; size_t n; } attr;
static attr find_attr(attr a, int type)
{
    while (a.n >= NLA_HDRLEN) {
        struct nlattr h;
        memcpy(&h,a.p,sizeof h);
        if (h.nla_len < NLA_HDRLEN || h.nla_len > a.n) break;
        if ((h.nla_type & NLA_TYPE_MASK) == type)
            return (attr){a.p + NLA_HDRLEN, h.nla_len - NLA_HDRLEN};
        size_t step=NLA_ALIGN(h.nla_len);
        if (step > a.n) break;
        a.p+=step;
        a.n-=step;
    }
    return (attr){0};
}
static long long number(attr a, int type)
{
    attr v=find_attr(a,type);
    uint16_t x; uint32_t y; uint64_t z;
    switch(v.n) {
    case 1: return v.p[0];
    case 2: memcpy(&x,v.p,2); return x;
    case 4: memcpy(&y,v.p,4); return y;
    case 8: memcpy(&z,v.p,8); return (long long)z;
    default: return -1;
    }
}
static attr query(int family,int cmd,int key,const void *value,int len,int flags)
{
    static union { struct nlmsghdr align; unsigned char buf[16384]; } reply;
    struct {
        struct nlmsghdr hdr;
        struct genlmsghdr gen;
        struct nlattr a;
        unsigned char val[32];
    } msg={0};
    if (len<0 || (size_t)len>sizeof msg.val) return (attr){0};
    int fd=socket(AF_NETLINK,SOCK_RAW|SOCK_CLOEXEC,NETLINK_GENERIC);
    if (fd<0) return (attr){0};
    msg.hdr.nlmsg_type=family;
    msg.hdr.nlmsg_len=NLMSG_LENGTH(GENL_HDRLEN+NLA_ALIGN(NLA_HDRLEN+len));
    msg.hdr.nlmsg_flags=NLM_F_REQUEST|flags;
    msg.hdr.nlmsg_seq=1;
    msg.gen.cmd=cmd;
    msg.gen.version=1;
    msg.a.nla_type=key;
    msg.a.nla_len=NLA_HDRLEN+len;
    memcpy(msg.val,value,len);
    struct sockaddr_nl nl={.nl_family=AF_NETLINK};
    struct pollfd pf={.fd=fd,.events=POLLIN};
    ssize_t n=-1;
    if (sendto(fd,&msg,msg.hdr.nlmsg_len,0,(struct sockaddr*)&nl,sizeof nl)>=0 &&
        poll(&pf,1,150)>0) {
        socklen_t size=sizeof nl;
        n=recvfrom(fd,reply.buf,sizeof reply.buf,MSG_DONTWAIT,(struct sockaddr*)&nl,&size);
    }
    close(fd);
    size_t base=NLMSG_HDRLEN+GENL_HDRLEN;
    struct nlmsghdr h;
    if (n<(ssize_t)base || nl.nl_pid!=0) return (attr){0};
    memcpy(&h,reply.buf,sizeof h);
    if (h.nlmsg_len<base || h.nlmsg_len>(size_t)n || h.nlmsg_seq!=1 || h.nlmsg_type!=family)
        return (attr){0};
    return (attr){reply.buf+base,h.nlmsg_len-base};
}
static long long bitrate(attr sta, int key)
{
    attr rate=find_attr(sta,key);
    long long b=number(rate,NL80211_RATE_INFO_BITRATE32);
    return b<0 ? number(rate,NL80211_RATE_INFO_BITRATE):b;
}
static void signal_field(const char *name,attr sta,int id)
{
    attr a=find_attr(sta,id);
    if (a.n==1 && (int8_t)a.p[0]<0) emit(",\"%s\":%d",name,(int8_t)a.p[0]);
    else emit(",\"%s\":null",name);
}
static void radio(void)
{
    static int family;
    uint32_t index=if_nametoindex("wlan0");
    long long freq=-1;
    attr sta={0},station_msg={0};
    if (index && family<=0) {
        attr a=query(GENL_ID_CTRL,CTRL_CMD_GETFAMILY,CTRL_ATTR_FAMILY_NAME,"nl80211",8,0);
        family=(int)number(a,CTRL_ATTR_FAMILY_ID);
    }
    if (index && family>0) {
        attr a=query(family,NL80211_CMD_GET_INTERFACE,NL80211_ATTR_IFINDEX,&index,4,0);
        freq=number(a,NL80211_ATTR_WIPHY_FREQ);
        a=query(family,NL80211_CMD_GET_STATION,NL80211_ATTR_IFINDEX,&index,4,NLM_F_DUMP);
        station_msg=a;
        sta=find_attr(a,NL80211_ATTR_STA_INFO);
    }
    emit(",\"radio\":{\"station_data\":%s",sta.p?"true":"false");
    field("mhz",freq);
    field("channel",freq>=2412 && freq<=2472 && (freq-2407)%5==0 ? (freq-2407)/5:-1);
    signal_field("dbm",sta,NL80211_STA_INFO_SIGNAL);
    signal_field("avg_dbm",sta,NL80211_STA_INFO_SIGNAL_AVG);
    signal_field("beacon_dbm",sta,NL80211_STA_INFO_BEACON_SIGNAL_AVG);
    field("tx_100kbps",bitrate(sta,NL80211_STA_INFO_TX_BITRATE));
    field("rx_100kbps",bitrate(sta,NL80211_STA_INFO_RX_BITRATE));
    field("connected_s",number(sta,NL80211_STA_INFO_CONNECTED_TIME));
    field("inactive_ms",number(sta,NL80211_STA_INFO_INACTIVE_TIME));
    field("tx_packets",number(sta,NL80211_STA_INFO_TX_PACKETS));
    field("rx_packets",number(sta,NL80211_STA_INFO_RX_PACKETS));
    /* Compare only snapshots from the same AP and continuous association. */
    static unsigned char last_mac[6];
    static long long previous[3],previous_age=-1;
    const int keys[]={NL80211_STA_INFO_TX_RETRIES,NL80211_STA_INFO_TX_FAILED,NL80211_STA_INFO_BEACON_LOSS};
    const char *names[]={"retries_delta","failures_delta","beacon_loss_delta"};
    long long age=number(sta,NL80211_STA_INFO_CONNECTED_TIME);
    attr mac=find_attr(station_msg,NL80211_ATTR_MAC);
    int same=mac.n==6 && previous_age>=0 && age>=previous_age && !memcmp(last_mac,mac.p,6);
    for(int i=0;i<3;i++) {
        long long current=number(sta,keys[i]);
        field(names[i],same && previous[i]>=0 && current>=previous[i] ? current-previous[i] : -1);
        previous[i]=current;
    }
    previous_age=mac.n==6?age:-1;
    if(mac.n==6) memcpy(last_mac,mac.p,6);
    field("tx_retries",number(sta,NL80211_STA_INFO_TX_RETRIES));
    field("tx_failed",number(sta,NL80211_STA_INFO_TX_FAILED));
    field("beacon_loss",number(sta,NL80211_STA_INFO_BEACON_LOSS));
    field("beacon_rx",number(sta,NL80211_STA_INFO_BEACON_RX));
    field("rx_drop_misc",number(sta,NL80211_STA_INFO_RX_DROP_MISC));
    emit("}");
}
